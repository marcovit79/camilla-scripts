import time

from selenium.webdriver.common.by import By
from utils.KeyboardInput import KeyboardInput
from utils.CanvasWrapper import CanvasWrapper
from utils.DownloadManager import DownloadManager


class ExportAliasArchivePage:
  
  WINDOW_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='window_1']")
  ARCHIVE_COMPUTATION_MAX_SECONDS = 60

  def __init__(self, driver, logger, hightlight = True, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.do_hightlight = hightlight
    self.canvas_wrapper = CanvasWrapper( self.driver, self.WINDOW_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.keyword = KeyboardInput(self.driver, self.logger)
    self.downloads = DownloadManager(self.logger)


  def export_archive( self, alias_dest_file ):
    time.sleep( 2 )
    try:
      self.canvas_wrapper.init_text_data()

      file_pos = self.canvas_wrapper.get_word_position_inside_line( r"^Nome file fisico.*$", "fisico" )
      file_pos['center']['x'] = file_pos['left'] + file_pos['width'] + 350

      elab_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*Elabora .*Chiudi$", "Elabora")
      close_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*Elabora .*Chiudi$", "Chiudi")
      
      if self.do_hightlight:
        self.canvas_wrapper.highlight([ file_pos, elab_pos, close_pos ])
        time.sleep( 4 )
        self.canvas_wrapper.highlight([])
      
      self.downloads.clean()
      
      self.canvas_wrapper.click(file_pos)
      time.sleep(1)
      self.keyword.send_backspace( 50 )
      self.keyword.send_characters('alias.csv')
      time.sleep(1)
      self.canvas_wrapper.click(elab_pos)
      time.sleep(2)
      self.canvas_wrapper.click(elab_pos)
      time.sleep(2)
      
      self.canvas_wrapper.init_text_data()

      try:
        continue_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*Cancella .. file.*$", "Cancella")
        continue_pos['center']['x'] = continue_pos['center']['x'] - 10
        if self.do_hightlight:
          self.canvas_wrapper.highlight([ continue_pos ])
          time.sleep( 2 )
          self.canvas_wrapper.highlight([])
        self.canvas_wrapper.click( continue_pos )
        time.sleep(4)
        self.canvas_wrapper.init_text_data() 
      except Exception as e:
        self.logger.warn(f"No file to replace .... continue: {e}")
      
      self.canvas_wrapper.wait_for_line( self.ARCHIVE_COMPUTATION_MAX_SECONDS, r"^.*messaggi Continua$" )
      accept_btn_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*messaggi Continua$", "Continua")
      
      if self.do_hightlight:
        self.canvas_wrapper.highlight([ accept_btn_pos ])
        time.sleep( 2 )
        self.canvas_wrapper.highlight([])
      
      time.sleep(1)
      self.canvas_wrapper.click( accept_btn_pos )
      time.sleep(1)
      
      downloaded = self.downloads.wait_for_download(expected_files=1, timeout_sec=120, poll_interval=5)
      self.logger.info(f"Downloaded files: {downloaded}")
      self.downloads.mv_download_by_name( "alias.csv", alias_dest_file )
      
      self.canvas_wrapper.click( close_pos )
      time.sleep(1)
      
    except Exception as e:
      self.logger.warn(f"An error occurred during articles archive export: {e}")
    
      
      
    