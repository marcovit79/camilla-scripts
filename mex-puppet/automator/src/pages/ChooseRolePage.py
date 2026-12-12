import time
from selenium.webdriver.common.by import By
from utils.KeyboardInput import KeyboardInput
from utils.CanvasWrapper import CanvasWrapper


class ChooseRolePage:

  WINDOW_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='viewgroup_view_s:1-el:screen_container']")
  APPLICATION_LOADING_MAX_SECONDS = 120

  def __init__(self, driver, logger, hightlight = True, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.keyword = KeyboardInput(driver, logger)
    self.do_hightlight = hightlight
    self.canvas_wrapper = CanvasWrapper( self.driver, self.WINDOW_CANVAS_LOCATOR, self.logger, wait_seconds)
    self._line_pos = None

  def wait_page_loading( self ):
    
    self._line_pos = self.canvas_wrapper.wait_for_line( \
        self.APPLICATION_LOADING_MAX_SECONDS, \
        r"^Livello di gestione temporaneo per questa sessione$" \
      )
   
    if self._line_pos:
      return True
    else:
      return False
  
  def select_role( self, role_prefix ):
    longest_line_pos = self.canvas_wrapper.get_line_position( \
                               r"^E.*consigliabile definire il livello di gestione in .Configurazione utenti.$")
    roles_dropdown_click = { \
        'x': longest_line_pos['left'] + longest_line_pos['width'] + 50, \
        'y': self._line_pos['center']['y']
      }
    
    if self.do_hightlight:
      self.canvas_wrapper.highlight([ self._line_pos, longest_line_pos, roles_dropdown_click ])
    
    self.canvas_wrapper.click(roles_dropdown_click)
    time.sleep(1)
    self.keyword.send_characters( role_prefix )
    time.sleep(1)

  def click_ok( self ):
    button_pos = self.canvas_wrapper.get_word_position_inside_line(r"^V? ?Continua ?X? ?Chiudi$", "Continua")
      
    if self.do_hightlight:
      self.canvas_wrapper.highlight([ button_pos ])
      time.sleep(5)
      self.canvas_wrapper.highlight([])
    
    self.canvas_wrapper.click(button_pos)
  
  def clean_main_menu( self ):
    line_pos = self.canvas_wrapper.wait_for_line( \
        self.APPLICATION_LOADING_MAX_SECONDS, \
        r"^.*Chiudi.*$" \
      )
    line_pos['center']['x'] = line_pos['left'] + line_pos['width'] - 20
    
    if self.do_hightlight:
      self.canvas_wrapper.highlight([ line_pos ])
      time.sleep(5)
      self.canvas_wrapper.highlight([])
    
    self.canvas_wrapper.click(line_pos)
    
       
    
