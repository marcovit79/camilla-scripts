import cv2
import pytesseract
import re
import pandas as pd

def populate_hierarchy_text(df):
  """
  Updates the 'text' column of a PyTesseract DataFrame for levels 2 (block), 
  3 (paragraph), and 4 (line) by aggregating the word-level (level 5) text.
  """
  # Create a copy to avoid SettingWithCopyWarning
  df = df.copy()
  
  # Ensure the text column is a string and handle NaN values
  df['text'] = df['text'].fillna('').astype(str)
  
  # Extract only valid words (level 5) that are not just whitespace
  words = df[(df['level'] == 5) & (df['text'].str.strip() != '')]
  
  # 1. Aggregate Lines (Level 4): Join words with a space
  lines = words.groupby(['page_num', 'block_num', 'par_num', 'line_num'])['text'].apply(' '.join)
  
  # 2. Aggregate Paragraphs (Level 3): Join lines with a single newline
  pars = lines.groupby(['page_num', 'block_num', 'par_num']).apply('\n'.join)
  
  # 3. Aggregate Blocks (Level 2): Join paragraphs with two newlines
  blocks = pars.groupby(['page_num', 'block_num']).apply('\n\n'.join)
  
  # Helper function to map aggregated text back to the corresponding rows in the DataFrame
  def update_level(level_id, index_cols, mapping_series):
      mask = df['level'] == level_id
      # Convert the identifier columns into a tuple for fast dictionary mapping
      keys = df.loc[mask, index_cols].apply(tuple, axis=1)
      # Update the text column, falling back to the original value if no match is found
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

  def __init__(self, file_path):
    self.file_path = file_path
    self.text_df = None
    self._apply_ocr()
  
  def _apply_ocr( self ):
    img = cv2.imread( self.file_path )
    if img is None:
      raise ValueError(f"Could not load image at {self.file_path}")
          
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    scaled = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    _, thresh = cv2.threshold(scaled, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    self.text_df = pytesseract.image_to_data(thresh, config='-l ita --psm 3', \
                                                        output_type=pytesseract.Output.DATAFRAME)
    self.text_df_enanched = populate_hierarchy_text( self.text_df )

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
    area = { 
      'page': int(df['page_num'].iloc[idx]), 
      'block': int(df['block_num'].iloc[idx]), 
      'parag': int(df['par_num'].iloc[idx]), 
      'line': int(df['line_num'].iloc[idx]),
      'word': int(df['word_num'].iloc[idx]), 
      'top': int(df['top'].iloc[idx] / 2), 
      'left': int(df['left'].iloc[idx] / 2),
      'width': int(df['width'].iloc[idx] / 2),
      'height': int(df['height'].iloc[idx] / 2),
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
  
  def get_word_position_inside_line( self, line_regex_pattern, word_regexp, case_sensitive=True ):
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
    ]
    if matched_words.shape[0] != 1:
      raise ValueError(f"Expected only one match for {word_regexp} but founded {matched_words.shape[0]}")
    
    word_area = self._df_row_to_dict( matched_words, 0)
    return word_area

  def get_block_position( self, regex_pattern, case_sensitive=True ):
    return self.__find_one_row_by_text_and_level( regex_pattern, self.BLOCK_LVL, case_sensitive)
  