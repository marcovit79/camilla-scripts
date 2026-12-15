import time

from selenium.webdriver.common.by import By
from utils.KeyboardInput import KeyboardInput
from utils.CanvasWrapper import CanvasWrapper


class ChooseCompanyPage:

  WINDOW_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='window_1']")
  FOOTER_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='viewgroup_view_win_lower_buttons_1_0_viewgroup']")
  MODAL_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='window_2']")

  def __init__(self, driver, logger, hightlight = True, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.do_hightlight = hightlight
    self.canvas_wrapper = CanvasWrapper(self.driver, self.WINDOW_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.footer_wrapper = CanvasWrapper(self.driver, self.FOOTER_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.modal_wrapper = CanvasWrapper(self.driver, self.MODAL_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.keyword = KeyboardInput(self.driver, self.logger)

  def choose_company_year(self, company_pattern, year):
    time.sleep( 1 )
    try:
      company_line_pos = self.canvas_wrapper.get_line_position( company_pattern )
      #scegli_data_pos = self.canvas_wrapper.get_word_position_inside_line( "^.*Crea azienda.* Modifica scegli dsta .*Apri azienda X chiudi$", "scegli")
      scegli_data_pos = self.footer_wrapper.get_word_position_inside_line( "^.*Crea azienda.*Scegli data e Apri azienda.*$", "Scegli")

      if self.do_hightlight:
        self.canvas_wrapper.highlight([ company_line_pos ])
        self.footer_wrapper.highlight([ scegli_data_pos ])
        time.sleep( 2 )
        self.canvas_wrapper.highlight([])
        self.footer_wrapper.highlight([])

      time.sleep(1)
      self.canvas_wrapper.click( company_line_pos )
      time.sleep(1)
      self.footer_wrapper.click( scegli_data_pos )
      time.sleep(1)

      year_pos = self.modal_wrapper.get_word_position_inside_line( "^.*2018.*2019.*2020.*2021.*2022.*2023.*$", f"{year}")
      ok_pos = self.modal_wrapper.get_word_position_inside_line( "^Calendario .*Ok .*Annulla$", "Ok")
      
      if self.do_hightlight:
        self.modal_wrapper.highlight([ year_pos, ok_pos ])
        time.sleep( 2 )
        self.modal_wrapper.highlight([])
      
      time.sleep(1)
      self.modal_wrapper.click( year_pos )
      time.sleep(1)
      self.modal_wrapper.click( ok_pos )
      
    except Exception as e:
      self.logger.warn(f"An error occurred during chose company and year: {e}")
    
