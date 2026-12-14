from selenium.webdriver.common.by import By
from utils.KeyboardInput import KeyboardInput
from utils.CanvasWrapper import CanvasWrapper


class ChooseCompanyPage:

  WINDOW_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='window_1']")

  def __init__(self, driver, logger, hightlight = True, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.do_hightlight = hightlight
    self.canvas_wrapper = CanvasWrapper(self.driver, self.WINDOW_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.keyword = KeyboardInput(self.driver, self.logger)

  def choose_company_year(self, company_pattern, year):
    time.sleep( 1 )
    try:
      company_line = self.canvas_wrapper.get_line_position( company_pattern )

      if self.do_hightlight:
        self.canvas_wrapper.highlight([ company_line ])
        time.sleep( 2 )
        self.canvas_wrapper.highlight([])
  
    except Exception as e:
      self.logger.warn(f"An error occurred during chose company and year: {e}")
    
