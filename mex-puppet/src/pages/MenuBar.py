import time

from selenium.webdriver.common.by import By
from utils.KeyboardInput import KeyboardInput
from utils.CanvasWrapper import CanvasWrapper


class MenuBar:

  MENU_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='window_0']")
  MENU_LINE_REGEXP = r"^.*Azienda.*Magazzino.*Fiscali.*Servizi.*Aiuto.*$"
  DEFAULT_AZIENDA_COORDS = {'x': 102, 'y': 11}
  
  SUBMENU_LEVELS = 6
  SUBMENU_CANVAS_LOCATORS = [
    (By.XPATH, f"//canvas[@id='window_{idx}']") for idx in range(1, SUBMENU_LEVELS)
  ]
  
  def __init__(self, driver, logger, hightlight = True, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.keyword = KeyboardInput(driver, logger)
    self.do_hightlight = hightlight
    self.menu_canvas_wrapper = CanvasWrapper( self.driver, self.MENU_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.submenu_canvas_wrapper = [
      CanvasWrapper( self.driver, locator, self.logger, wait_seconds) \
      for locator in self.SUBMENU_CANVAS_LOCATORS
    ]
  
  def reinit( self ):
    self.menu_canvas_wrapper.click( self.DEFAULT_AZIENDA_COORDS )

  def select_command( self, menu, submenus, case_sensitive=True ):
    try:
      time.sleep( 1 )
      if menu == None or self._select_menu( menu, case_sensitive):
        for lvl, submenu in enumerate( submenus ):
          time.sleep( 1 )
          if not self._select_submenu( lvl, submenu, case_sensitive):
            break
        time.sleep( 1 )
    except Exception as e:
      self.logger.warn(f"An error occurred selecting menu: {e}")
    

  def _select_menu( self, menu_name, case_sensitive=True ):
    self.menu_canvas_wrapper.init_text_data()
    menu_pos = self.menu_canvas_wrapper.get_word_position_inside_line( self.MENU_LINE_REGEXP, menu_name, case_sensitive )
    if menu_pos:
      self.logger.debug(f"Select menu {menu_name}.")
      self._hightlight( self.menu_canvas_wrapper, menu_pos)
      self.menu_canvas_wrapper.click( menu_pos )
      return True
    else:
      self.logger.debug(f"Menu {menu_name} NOT FOUND!")
      return False

  def _select_submenu( self, lvl, menu_name, case_sensitive=True ):
    self.submenu_canvas_wrapper[lvl].init_text_data()
    menu_pos = self.submenu_canvas_wrapper[lvl].get_line_position( menu_name, case_sensitive )
    if menu_pos:
      self._hightlight( self.submenu_canvas_wrapper[lvl], menu_pos)
      self.submenu_canvas_wrapper[lvl].click( menu_pos )
      self.logger.debug(f"Select submenu {menu_name} lvl={lvl}.")
      return True
    else:
      self.logger.debug(f"Submenu lvl={lvl} {menu_name} NOT FOUND!")
      return False

  def _hightlight( self, canvas, pos ):
    if self.do_hightlight:
      canvas.highlight([ pos ])
      time.sleep( 2 )
      canvas.highlight([])
