from selenium.webdriver.common.by import By
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

import cv2
import pytesseract
import tempfile
import os
import time

from utils.OcrWrapper import OcrWrapper
from utils.drawing_utils import draw_debug_rectangle


class CanvasWrapper:
  
  def __init__(self, driver, locator, logger, wait_seconds = 10):
    self.driver = driver
    self.locator = locator
    self.logger = logger
    self.wait = WebDriverWait(self.driver, wait_seconds)
    self.keep = True
    self._last_screenshot = None
    self._last_ocr = None

  @staticmethod
  def _resolve_tmp_dir():
    env_dir = os.environ.get("MEX_PUPPET_TMP_DIR", "").strip()
    tmp_dir = env_dir if env_dir else os.path.join(tempfile.gettempdir(), "mex-puppet")
    os.makedirs(tmp_dir, exist_ok=True)
    return tmp_dir

  def __get_screenshot( self ):
    try:
      tmp_dir = self._resolve_tmp_dir()
      temp = tempfile.NamedTemporaryFile(
        dir=tmp_dir,
        prefix="canvas_",
        suffix=".png",
        delete=not self.keep,
        delete_on_close=not self.keep,
      )
      filename = temp.name

      canvas = self.wait.until(EC.element_to_be_clickable(self.locator))
      canvas.screenshot(filename)
      os.chmod(filename, 0o666) # TO DO: remove this line and fix docker access issue
      
      if self._last_screenshot and not self.keep:
        os.remove(self._last_screenshot)
      
      self._last_screenshot = filename
      return filename
    except Exception as e:
      self.logger.warn(f"Error creating screenshot of {self.locator}: {e}")
      return None

  def init_text_data( self ):
    self.logger.debug(f"--- Get text of location {self.locator}")
    try:
      filename = self.__get_screenshot()
      self.logger.debug(f"--- screenshot {filename}")
      
      if filename:
        self._last_ocr = OcrWrapper(filename)
        self._last_ocr.to_csv()

        return True
      else:
        return False
    except Exception as e:
      self.logger.warn(f"Error {e}")
      return False
  
  def get_line_position( self, regex_pattern, case_sensitive=True ):
    if self._last_ocr == None:
      self.init_text_data()
    
    if self._last_ocr:
      return self._last_ocr.get_line_position( regex_pattern, case_sensitive )
    else:
      return None

  def get_line_position_by_index(
    self,
    regex_pattern,
    case_sensitive=True,
    occurrences=1,
    index=0,
  ):
    if self._last_ocr == None:
      self.init_text_data()

    if self._last_ocr:
      return self._last_ocr.get_line_position_by_index(
        regex_pattern,
        case_sensitive,
        occurrences=occurrences,
        index=index,
      )
    else:
      return None

  def get_word_position_inside_line(
    self,
    line_regex_pattern,
    word_regexp,
    case_sensitive=True,
    occurrences=1,
    index=0,
  ):
    if self._last_ocr == None:
      self.init_text_data()
    
    if self._last_ocr:
      return self._last_ocr.get_word_position_inside_line(
        line_regex_pattern,
        word_regexp,
        case_sensitive,
        occurrences=occurrences,
        index=index,
      )
    else:
      return None

  def wait_for_line(self, wait_time_sec, line_regex_pattern, case_sensitive=True ):
    start_time = time.time()
    line_pos = None
    while not line_pos and (time.time() - start_time) <= wait_time_sec:
      time.sleep( 5 )
      try:
        self.init_text_data()
        line_pos = self.get_line_position( line_regex_pattern, case_sensitive)
      except Exception as e:
        self.logger.warn(f"An error occurred: {e}")
    self.logger.debug(f"Waited {(time.time() - start_time)} seconds")
    return line_pos

  def get_close_button_position( self, prefer="bottom", threshold=0.80, min_y=0 ):
    if self._last_ocr == None:
      self.init_text_data()

    if self._last_ocr:
      return self._last_ocr.get_close_button_position(
        prefer=prefer,
        threshold=threshold,
        min_y=min_y,
      )
    else:
      return None

  def get_elabora_button_position( self, prefer="bottom", min_y=0 ):
    if self._last_ocr == None:
      self.init_text_data()

    if self._last_ocr:
      return self._last_ocr.get_elabora_button_position(
        prefer=prefer,
        min_y=min_y,
      )
    else:
      return None

  get_elabora_button_pos = get_elabora_button_position

  def wait_for_close_button( self, wait_time_sec, prefer="bottom", threshold=0.80, min_y=0, fallback_chiudi=True ):
    start_time = time.time()
    close_pos = None
    while not close_pos and (time.time() - start_time) <= wait_time_sec:
      time.sleep( 5 )
      try:
        self.init_text_data()
        try:
          close_pos = self.get_close_button_position(
            prefer=prefer,
            threshold=threshold,
            min_y=min_y,
          )
        except ValueError:
          if fallback_chiudi:
            line_pos = self.get_line_position(r"^.*Chiudi.*$")
            line_pos['center']['x'] = line_pos['left'] + line_pos['width'] - 20
            close_pos = line_pos
          else:
            raise
      except Exception as e:
        self.logger.warn(f"An error occurred: {e}")
    self.logger.debug(f"Waited {(time.time() - start_time)} seconds")
    return close_pos
   
    

  def _onscreen_hightlight( self, areas ):
    if isinstance(areas, dict):
      areas = [areas]

    canvas = self.wait.until(EC.element_to_be_clickable(self.locator))

    js_script = """
    const canvas = arguments[0];
    const areas = arguments[1];
    const rect = canvas.getBoundingClientRect();
    const svgNS = "http://www.w3.org/2000/svg";

    let svg = document.getElementById("mex-puppet-highlight-svg");
    if (!svg) {
      svg = document.createElementNS(svgNS, "svg");
      svg.setAttribute("id", "mex-puppet-highlight-svg");
      document.body.appendChild(svg);
    } else {
      svg.innerHTML = "";
    }

    svg.style.position = "absolute";
    svg.style.left = (rect.left + window.scrollX) + "px";
    svg.style.top = (rect.top + window.scrollY) + "px";
    svg.style.width = rect.width + "px";
    svg.style.height = rect.height + "px";
    svg.style.pointerEvents = "none";
    svg.style.zIndex = "2147483647";
    svg.setAttribute("width", rect.width);
    svg.setAttribute("height", rect.height);
    svg.setAttribute("viewBox", `0 0 ${rect.width} ${rect.height}`);

    const appendCircle = (cx, cy) => {
      const circle = document.createElementNS(svgNS, "circle");
      circle.setAttribute("cx", cx);
      circle.setAttribute("cy", cy);
      circle.setAttribute("r", 2);
      circle.setAttribute("fill", "rgb(255, 0, 0)");
      circle.style.pointerEvents = "none";
      svg.appendChild(circle);
    };

    for (const area of areas) {
      if (area.left !== undefined && area.top !== undefined && area.width !== undefined && area.height !== undefined) {
        const box = document.createElementNS(svgNS, "rect");
        box.setAttribute("x", area.left);
        box.setAttribute("y", area.top);
        box.setAttribute("width", area.width);
        box.setAttribute("height", area.height);
        box.setAttribute("fill", "none");
        box.setAttribute("stroke", "rgb(255, 0, 0)");
        box.setAttribute("stroke-width", "2");
        box.style.pointerEvents = "none";
        svg.appendChild(box);

        if (area.center && area.center.x !== undefined && area.center.y !== undefined) {
          appendCircle(area.center.x, area.center.y);
        }
      } else if (area.x !== undefined && area.y !== undefined) {
        appendCircle(area.x, area.y);
      }
    }

    return true;
    """
    return self.driver.execute_script(js_script, canvas, areas)

  def highlight( self, areas ):
    if isinstance(areas, dict):
      areas = [areas]

    self.logger.debug(f"Hightlight areas: {areas}")
    if not self._last_screenshot:
      self.__get_screenshot()

    if self._last_screenshot:
      draw_debug_rectangle(self._last_screenshot, areas)
      self.logger.debug(f"Updated screenshot saved to: {self._last_screenshot}")
      self._onscreen_hightlight(areas)
      return True
    else:
      return False

  def click( self, coords ):
    if isinstance(coords, dict) and 'center' in coords:
      coords = coords['center']

    if not isinstance(coords, dict) or 'x' not in coords or 'y' not in coords:
      raise ValueError(f"Expected a dictionary with 'x' and 'y' keys, got: {coords}")

    canvas = self.wait.until(EC.element_to_be_clickable(self.locator))
    rect = canvas.rect

    # In Selenium 4 (W3C Actions), move_to_element_with_offset is relative to the element's center
    offset_x = round(coords['x'] - (rect['width'] / 2))
    offset_y = round(coords['y'] - (rect['height'] / 2))

    self.logger.debug(f"Clicking canvas at ({coords['x']}, {coords['y']}) [center offset: ({offset_x}, {offset_y})]")
    ActionChains(self.driver).move_to_element_with_offset(canvas, offset_x, offset_y).click().perform()
    return True



