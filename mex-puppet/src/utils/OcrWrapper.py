import cv2
import numpy as np
import pytesseract
import re
import pandas as pd


def _build_close_x_template():
  """Builds a 14x14 grayscale template matching Mexal's 8x8 dialog close 'X' icon."""
  tpl = np.full((14, 14), 235, dtype=np.uint8)
  cv2.line(tpl, (3, 3), (10, 10), 100, 1, cv2.LINE_AA)
  cv2.line(tpl, (10, 3), (3, 10), 100, 1, cv2.LINE_AA)
  return tpl


def _keep_large_components(binary_mask, min_area):
  """Keeps only 4-connected components whose pixel area is at least `min_area`."""
  num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
    binary_mask, connectivity=4
  )
  keep = np.zeros(num_labels, dtype=np.uint8)
  for label_idx in range(1, num_labels):
    if stats[label_idx, cv2.CC_STAT_AREA] >= min_area:
      keep[label_idx] = 1
  return keep[labels]


def populate_hierarchy_text(df, scale_factor=1, min_conf=20.0):
  """
  Updates the 'text' column of a PyTesseract DataFrame for levels 2 (block),
  3 (paragraph), and 4 (line) by aggregating valid word-level (level 5) text.
  Filters out low-confidence noise and tiny sub-glyph icon specks before aggregation.
  """
  # Create a copy to avoid SettingWithCopyWarning
  df = df.copy()

  # Ensure the text column is a string and handle NaN values
  df['text'] = df['text'].fillna('').astype(str)

  is_word = df['level'] == 5
  stripped = df['text'].str.strip()
  conf = pd.to_numeric(df['conf'], errors='coerce').fillna(-1.0)
  width = pd.to_numeric(df['width'], errors='coerce').fillna(0.0)
  height = pd.to_numeric(df['height'], errors='coerce').fillna(0.0)

  # Exclude micro-specks (e.g., 1x1 dots or 4x2 dropdown carets) that pollute line ends
  is_tiny_punct = (height < 3 * scale_factor) & (~stripped.str.contains(r'[A-Za-z0-9]', regex=True))
  is_tiny_dot = (width <= 2 * scale_factor) & (height <= 2 * scale_factor)

  valid_word_mask = (
    is_word
    & (stripped != '')
    & (conf >= min_conf)
    & (~is_tiny_punct)
    & (~is_tiny_dot)
  )

  # Clear filtered noise word text so word-level queries stay consistent with aggregated lines
  df.loc[is_word & (~valid_word_mask), 'text'] = ''
  df.loc[valid_word_mask, 'text'] = stripped[valid_word_mask]

  words = df[valid_word_mask]
  if words.empty:
    return df

  # 1. Aggregate Lines (Level 4): Join words with a space
  lines = words.groupby(['page_num', 'block_num', 'par_num', 'line_num'])['text'].apply(' '.join)

  # 2. Aggregate Paragraphs (Level 3): Join lines with a single newline
  pars = lines.groupby(['page_num', 'block_num', 'par_num']).apply('\n'.join)

  # 3. Aggregate Blocks (Level 2): Join paragraphs with two newlines
  blocks = pars.groupby(['page_num', 'block_num']).apply('\n\n'.join)

  # Helper function to map aggregated text back to the corresponding rows in the DataFrame
  def update_level(level_id, index_cols, mapping_series):
    if mapping_series.empty:
      return
    mask = df['level'] == level_id
    if not mask.any():
      return
    keys = df.loc[mask, index_cols].apply(tuple, axis=1)
    df.loc[mask, 'text'] = keys.map(mapping_series.to_dict()).fillna(df.loc[mask, 'text'])

  # Apply the updates to lines, paragraphs, and blocks
  update_level(4, ['page_num', 'block_num', 'par_num', 'line_num'], lines)
  update_level(3, ['page_num', 'block_num', 'par_num'], pars)
  update_level(2, ['page_num', 'block_num'], blocks)

  return df


class OcrWrapper:

  PAGE_LVL = 1
  BLOCK_LVL = 2
  PARAGRAPH_LVL = 3
  LINE_LVL = 4
  WORD_LVL = 5

  SCALE_FACTOR = 3
  DARK_SURFACE_THRESHOLD = 145
  MIN_SURFACE_AREA = 300
  BG_KERNEL_SIZE = 21
  CONTRAST_GAIN = 1.25
  NOISE_FLOOR = 10.0
  MIN_WORD_CONF = 20.0
  PRIMARY_BUTTON_BGR = (124.0, 110.0, 71.0)
  PRIMARY_BUTTON_COLOR_TOL = 32.0

  def __init__(self, file_path):
    self.file_path = file_path
    self.scale_factor = self.SCALE_FACTOR
    self._bgr_img = None
    self._gray_img = None
    self.text_df = None
    self.text_df_enanched = None
    self._apply_ocr()

  def _preprocess_image(self, img):
    """
    Normalizes mixed-polarity UI screenshots (dark text on light surfaces AND
    light text on dark surfaces) into crisp dark text on a uniform white
    background, preserving anti-aliasing and upscaling for Tesseract 5 LSTM.
    """
    if img.ndim == 2:
      bgr = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:
      bgr = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    else:
      bgr = img

    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    lum = lab[:, :, 0].astype(np.float32)

    # 1. Build a pixel-exact dark vs. light UI surface mask via connected components
    raw_light = (lum >= self.DARK_SURFACE_THRESHOLD).astype(np.uint8)
    clean_light = _keep_large_components(raw_light, self.MIN_SURFACE_AREA)
    dark_mask = 1 - clean_light
    dark_mask = _keep_large_components(dark_mask, self.MIN_SURFACE_AREA)

    # Detach thin 1-2px dark glyphs touching a dark surface boundary (e.g. highlighted menu items)
    detach_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
    dark_mask = cv2.morphologyEx(dark_mask, cv2.MORPH_OPEN, detach_kernel)

    # 2. Estimate local background strictly within each surface polarity (zero border bleed)
    ksize = (self.BG_KERNEL_SIZE, self.BG_KERNEL_SIZE)
    m_dark = dark_mask.astype(np.float32)
    m_light = 1.0 - m_dark

    bg_dark = cv2.boxFilter(lum * m_dark, -1, ksize, normalize=False) / np.maximum(
      cv2.boxFilter(m_dark, -1, ksize, normalize=False), 1e-4
    )
    bg_light = cv2.boxFilter(lum * m_light, -1, ksize, normalize=False) / np.maximum(
      cv2.boxFilter(m_light, -1, ksize, normalize=False), 1e-4
    )

    is_dark = dark_mask > 0
    bg = np.where(is_dark, bg_dark, bg_light)

    # 3. Signed foreground extraction onto a pure white (255) canvas
    fg = np.where(is_dark, np.maximum(0.0, lum - bg), np.maximum(0.0, bg - lum))
    denom = np.where(is_dark, np.maximum(255.0 - bg, 80.0), np.maximum(bg, 80.0))

    norm_fg = np.clip((fg / denom) * 255.0 * self.CONTRAST_GAIN, 0.0, 255.0)
    norm_fg = np.where(fg < self.NOISE_FLOOR, 0.0, norm_fg)

    normalized = np.clip(255.0 - norm_fg, 0, 255).astype(np.uint8)
    return cv2.resize(
      normalized,
      None,
      fx=self.scale_factor,
      fy=self.scale_factor,
      interpolation=cv2.INTER_CUBIC,
    )

  def _apply_ocr( self ):
    img = cv2.imread( self.file_path )
    if img is None:
      raise ValueError(f"Could not load image at {self.file_path}")

    if img.ndim == 2:
      self._bgr_img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
      self._gray_img = img.copy()
    elif img.shape[2] == 4:
      self._bgr_img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
      self._gray_img = cv2.cvtColor(self._bgr_img, cv2.COLOR_BGR2GRAY)
    else:
      self._bgr_img = img.copy()
      self._gray_img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    processed = self._preprocess_image(self._bgr_img)
    self.text_df = pytesseract.image_to_data(
      processed,
      config='-l ita --psm 3',
      output_type=pytesseract.Output.DATAFRAME,
    )
    self.text_df_enanched = populate_hierarchy_text(
      self.text_df,
      scale_factor=self.scale_factor,
      min_conf=self.MIN_WORD_CONF,
    )

  def to_csv( self, file_path = None ):
    if file_path:
      dest_path = file_path
    else:
      dest_path = self.file_path.replace(".png", ".csv")
    self.text_df_enanched.to_csv( dest_path, sep=';', index=False)

  def full_text( self ):
    df = self.text_df_enanched

    blocks = df[df['level'] == 2].copy()
    blocks['text'] = blocks['text'].fillna('')
    valid_blocks = blocks[blocks['text'].str.strip() != '']
    
    full_text = "\n\n".join(valid_blocks['text'].tolist())
    return full_text
  
  def __str__( self ):
    return self.full_text()

  
  def __find_rows_by_text_and_level(self, regex_pattern, target_level, case_sensitive, ):
    df = self.text_df_enanched
    df['text'] = df['text'].fillna('').astype(str)
    
    # Apply the level filter and the regex text filter
    flags = 0 if case_sensitive else re.IGNORECASE
    
    matched_rows = df[
        (df['level'] == target_level) & 
        (df['text'].str.contains(regex_pattern, regex=True, flags=flags))
    ]  
    return matched_rows
  
  def _df_row_to_dict( self, df, idx ):
    scale = self.scale_factor
    area = { 
      'page': int(df['page_num'].iloc[idx]), 
      'block': int(df['block_num'].iloc[idx]), 
      'parag': int(df['par_num'].iloc[idx]), 
      'line': int(df['line_num'].iloc[idx]),
      'word': int(df['word_num'].iloc[idx]), 
      'top': int(df['top'].iloc[idx] / scale), 
      'left': int(df['left'].iloc[idx] / scale),
      'width': int(df['width'].iloc[idx] / scale),
      'height': int(df['height'].iloc[idx] / scale),
      'text': str(df['text'].iloc[idx]),
    }

    area['center'] = {
        'x': int(area['left'] + area['width'] / 2),
        'y': int(area['top'] + area['height'] / 2),
      }
    return area

  def __find_one_row_by_text_and_level(self, regex_pattern, target_level, case_sensitive):
    result_df = self.__find_rows_by_text_and_level( regex_pattern, target_level, case_sensitive)
    if result_df.shape[0] != 1:
      raise ValueError(f"Expected only one match for {regex_pattern} but founded {result_df.shape[0]}")
    
    area = self._df_row_to_dict( result_df, 0)
    return area
  
  def get_line_position( self, regex_pattern, case_sensitive=True ):
    return self.__find_one_row_by_text_and_level( regex_pattern, self.LINE_LVL, case_sensitive)

  def get_line_position_by_index(
    self,
    regex_pattern,
    case_sensitive=True,
    occurrences=1,
    index=0,
  ):
    if isinstance(occurrences, bool) or not isinstance(occurrences, int) or occurrences < 1:
      raise ValueError(f"occurrences must be a positive integer (>= 1), got {occurrences!r}")
    if isinstance(index, bool) or not isinstance(index, int) or index < 0 or index >= occurrences:
      raise ValueError(
        f"index must be an integer in [0, {occurrences - 1}], got {index!r}"
      )

    result_df = self.__find_rows_by_text_and_level( regex_pattern, self.LINE_LVL, case_sensitive ).sort_values(['top', 'left'])
    if result_df.shape[0] != occurrences:
      raise ValueError(
        f"Expected {occurrences} match(es) for {regex_pattern} but found {result_df.shape[0]}"
      )

    area = self._df_row_to_dict( result_df, index )
    return area
  
  def get_word_position_inside_line(
    self,
    line_regex_pattern,
    word_regexp,
    case_sensitive=True,
    occurrences=1,
    index=0,
  ):
    if isinstance(occurrences, bool) or not isinstance(occurrences, int) or occurrences < 1:
      raise ValueError(f"occurrences must be a positive integer (>= 1), got {occurrences!r}")
    if isinstance(index, bool) or not isinstance(index, int) or index < 0 or index >= occurrences:
      raise ValueError(
        f"index must be an integer in [0, {occurrences - 1}], got {index!r}"
      )

    line = self.get_line_position( line_regex_pattern, case_sensitive )

    flags = 0 if case_sensitive else re.IGNORECASE

    df = self.text_df_enanched
    matched_words = df[
        (df['level'] == self.WORD_LVL) &
        (df['page_num'] == line['page']) &
        (df['block_num'] == line['block']) &
        (df['par_num'] == line['parag']) &
        (df['line_num'] == line['line']) &
        (df['text'].str.contains(word_regexp, regex=True, flags=flags))
    ].sort_values('word_num')
    if matched_words.shape[0] != occurrences:
      raise ValueError(
        f"Expected {occurrences} match(es) for {word_regexp} but found {matched_words.shape[0]}"
      )

    word_area = self._df_row_to_dict( matched_words, index )
    return word_area

  def get_block_position( self, regex_pattern, case_sensitive=True ):
    return self.__find_one_row_by_text_and_level( regex_pattern, self.BLOCK_LVL, case_sensitive)

  def find_close_buttons( self, threshold=0.80, min_y=0 ):
    """
    Detects Mexal dialog close 'X' icon buttons (light background, 8x8 dark diagonal cross)
    via normalized template matching. Returns matches sorted top-to-bottom.
    """
    if self._gray_img is None:
      return []

    gray = self._gray_img
    tpl = _build_close_x_template()
    th, tw = tpl.shape
    if gray.shape[0] < th or gray.shape[1] < tw:
      return []

    res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
    if min_y > 0:
      res[:min_y, :] = -1.0

    ys, xs = np.where(res >= threshold)
    candidates = sorted(
      [(float(res[y, x]), int(x), int(y)) for y, x in zip(ys, xs)],
      reverse=True,
    )

    kept = []
    for score, x, y in candidates:
      cx, cy = x + tw // 2, y + th // 2
      if any(abs(cx - k['center']['x']) < 16 and abs(cy - k['center']['y']) < 16 for k in kept):
        continue
      patch = gray[y:y + th, x:x + tw]
      border = np.concatenate([patch[0, :], patch[-1, :], patch[:, 0], patch[:, -1]])
      bg = float(np.median(border))
      fg = float(patch[3:11, 3:11].min())
      # Require light background (excludes white-on-dark session close icons) and clear stroke contrast
      if bg < 180.0 or (bg - fg) < 60.0:
        continue
      kept.append({
        'left': x,
        'top': y,
        'width': tw,
        'height': th,
        'center': {'x': cx, 'y': cy},
        'text': 'X',
        'score': round(score, 3),
      })

    kept.sort(key=lambda item: (item['center']['y'], item['center']['x']))
    return kept

  def get_close_button_position( self, prefer="bottom", threshold=0.80, min_y=0 ):
    """
    Returns the position dict of a dialog close 'X' button.
    `prefer`: 'bottom' (default, footer action button) or 'top' (title bar icon).
    """
    buttons = self.find_close_buttons(threshold=threshold, min_y=min_y)
    if not buttons:
      raise ValueError("No close 'X' button found in canvas.")
    if prefer == "top":
      return buttons[0]
    return buttons[-1]

  def find_primary_buttons( self, label_regex=None, case_sensitive=False, min_y=0 ):
    """
    Detects Mexal dark-teal primary action buttons (e.g. '✓ Elabora', '✓ Continua')
    by surface color/geometry and confirms their label via focused button-crop OCR.
    Returns matches sorted top-to-bottom.
    """
    if self._bgr_img is None:
      return []

    bgr = self._bgr_img.astype(np.float32)
    target = np.array(self.PRIMARY_BUTTON_BGR, dtype=np.float32)
    dist = np.linalg.norm(bgr - target, axis=2)
    mask = (dist <= self.PRIMARY_BUTTON_COLOR_TOL).astype(np.uint8)
    if min_y > 0:
      mask[:min_y, :] = 0

    close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, close_kernel)

    num_labels, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(label_regex, flags) if label_regex else None

    buttons = []
    for label_idx in range(1, num_labels):
      x, y, w, h, area = stats[label_idx]
      if not (30 <= w <= 160 and 22 <= h <= 60 and area >= 600):
        continue
      if (area / float(w * h)) < 0.70:
        continue

      # Inset vertically by 3px to exclude rounded white outer corners before focused OCR
      inset_y = min(3, max(0, (h - 10) // 2))
      inset_x = min(1, max(0, (w - 10) // 2))
      crop = self._bgr_img[y + inset_y:y + h - inset_y, x + inset_x:x + w - inset_x]
      lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
      lum = lab[:, :, 0].astype(np.float32)
      bg = float(np.median(lum))
      fg = np.maximum(0.0, lum - bg)
      norm = np.clip(
        255.0 - (fg / max(255.0 - bg, 60.0)) * 255.0 * self.CONTRAST_GAIN,
        0,
        255,
      ).astype(np.uint8)
      norm = cv2.copyMakeBorder(norm, 6, 6, 6, 6, cv2.BORDER_CONSTANT, value=255)
      up = cv2.resize(
        norm,
        None,
        fx=self.scale_factor,
        fy=self.scale_factor,
        interpolation=cv2.INTER_CUBIC,
      )
      text = " ".join(pytesseract.image_to_string(up, config='-l ita --psm 6').split())
      if pattern is not None and not pattern.search(text):
        continue

      buttons.append({
        'left': int(x),
        'top': int(y),
        'width': int(w),
        'height': int(h),
        'center': {'x': int(x + w // 2), 'y': int(y + h // 2)},
        'text': text,
      })

    buttons.sort(key=lambda item: (item['center']['y'], item['center']['x']))
    return buttons

  def get_elabora_button_position( self, prefer="bottom", min_y=0 ):
    """
    Returns the position dict of the 'Elabora' action button.
    Uses dark-teal primary button detection with focused OCR first, then falls back
    to full-canvas OCR for legacy light-theme dialogs.
    """
    buttons = self.find_primary_buttons(
      label_regex=r"\bElabora\b",
      case_sensitive=False,
      min_y=min_y,
    )
    if buttons:
      return buttons[0] if prefer == "top" else buttons[-1]

    try:
      return self.get_word_position_inside_line(
        r"^.*\bElabora\b.*$",
        r"^Elabora$",
        case_sensitive=False,
      )
    except ValueError as exc:
      raise ValueError("No 'Elabora' button found in canvas.") from exc
