import time

from selenium.webdriver.common.by import By
from utils.KeyboardInput import KeyboardInput
from utils.CanvasWrapper import CanvasWrapper
from utils.DownloadManager import DownloadManager


class PrintArticlesCategoriesPage:
  
  WINDOW_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='window_1']")
  WINDOW_CANVAS_2_LOCATOR = (By.XPATH, "//canvas[@id='window_2']")
  INVENTORY_COMPUTATION_MAX_SECONDS = 180

  def __init__(self, driver, logger, hightlight = True, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.do_hightlight = hightlight
    self.canvas_wrapper = CanvasWrapper( self.driver, self.WINDOW_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.canvas_wrapper_2 = CanvasWrapper( self.driver, self.WINDOW_CANVAS_2_LOCATOR, self.logger, wait_seconds)
    self.keyword = KeyboardInput(self.driver, self.logger)
    self.downloads = DownloadManager(self.logger)


  def export_articles_categories( self, dest_file_path ):
    time.sleep( 2 )
    try:
      self.canvas_wrapper.init_text_data()
      button_pos = self.canvas_wrapper.get_word_position_inside_line( "^.*Se.eziona ?X? ?Chiudi$", "Se.eziona", case_sensitive = False )
        
      if self.do_hightlight:
        self.canvas_wrapper.highlight([ button_pos ])
        time.sleep( 2 )
        self.canvas_wrapper.highlight([])
      
      time.sleep(1)
      self.canvas_wrapper.click( button_pos )

      time.sleep(1)
      self.canvas_wrapper.init_text_data()
      stamp_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*st.mp. X Chiudi$", r"^.*St.mp.*$", case_sensitive = False )
      close_ext_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*st.mp. X Chiudi$", r"Chiudi", case_sensitive = False )

      if self.do_hightlight:
        self.canvas_wrapper.highlight([ stamp_pos, close_ext_pos ])
        time.sleep( 2 )
        self.canvas_wrapper.highlight([])
      
      time.sleep(1)
      self.canvas_wrapper.click( stamp_pos )

      time.sleep(2)
      self.canvas_wrapper_2.init_text_data()
      word_pos = self.canvas_wrapper_2.get_word_position_inside_line( r"^Word$", r"Word" )
      esegui_pos = self.canvas_wrapper_2.get_word_position_inside_line( r"^Esegui Non$", r"Esegui" )

      if self.do_hightlight:
        self.canvas_wrapper_2.highlight([ word_pos, esegui_pos ])
        time.sleep( 3 )
        self.canvas_wrapper_2.highlight([])
      
      time.sleep(1)
      self.canvas_wrapper_2.click( word_pos )
      time.sleep(1)
      self.canvas_wrapper_2.click( esegui_pos )
      time.sleep( 2 )
      downloaded = self.downloads.wait_for_download(timeout_sec=120, poll_interval=5)
      self.logger.info(f"Downloaded files: {downloaded}")
      time.sleep( 2 )
      self.downloads.move_last_download( dest_file_path )
      self.canvas_wrapper.click(close_ext_pos)
      time.sleep( 1 )
      
    except Exception as e:
      self.logger.warn(f"An error occurred selecting articles categories printing: {e}")
    
      
      
    