import time

from selenium.webdriver.common.by import By
from utils.KeyboardInput import KeyboardInput
from utils.CanvasWrapper import CanvasWrapper
from utils.DownloadManager import DownloadManager


class ExportArticlesArchivePage:
  
  WINDOW_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='window_1']")
  ARCHIVE_COMPUTATION_MAX_SECONDS = 60

  def __init__(self, driver, logger, hightlight = True, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.do_hightlight = hightlight
    self.canvas_wrapper = CanvasWrapper( self.driver, self.WINDOW_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.keyword = KeyboardInput(self.driver, self.logger)
    self.downloads = DownloadManager(self.logger)


  def export_archive( self, anag_archive_dest_file, prices_archive_dest_file ):
    time.sleep( 2 )
    try:
      self.canvas_wrapper.init_text_data() 
      type_pos = self.canvas_wrapper.get_line_position( r"^Tipo articolo/prestazione$" )
      type_pos['center']['x'] = type_pos['left'] + type_pos['width'] + 150
      
      next_page_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*Elabora .*Chiudi$", "Chiudi")
      next_page_pos['center']['x'] = next_page_pos['left'] + next_page_pos['width'] - 5
      next_page_pos['center']['y'] = next_page_pos['center']['y'] - 40
      
      if self.do_hightlight:
        self.canvas_wrapper.highlight([ type_pos, next_page_pos ])
        time.sleep( 4 )
        self.canvas_wrapper.highlight([])
      
      self.canvas_wrapper.click(type_pos)
      time.sleep( 1 )
      self.keyword.send_backspace( 10 )
      self.keyword.send_characters('A')
      
      time.sleep( 2 )
      self.canvas_wrapper.click(next_page_pos)
      time.sleep( 1 )
      
      self.canvas_wrapper.init_text_data() 
      
      precanc_pos = self.canvas_wrapper.get_line_position( r"^Articoli.prestazioni precanc$" )
      precanc_pos['center']['x'] = precanc_pos['left'] + precanc_pos['width'] + 105

      file_anag_pos = self.canvas_wrapper.get_line_position( r"^Nome del file fisico esterno anagrafica$" )
      file_anag_pos['center']['x'] = file_anag_pos['left'] + file_anag_pos['width'] + 350

      file_price_pos = self.canvas_wrapper.get_line_position( r"^Nome file fisico listini articolo$" )
      file_price_pos['center']['x'] = file_price_pos['left'] + file_price_pos['width'] + 380

      elab_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*Elabora .*Chiudi$", "Elabora")
      close_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*Elabora .*Chiudi$", "Chiudi")
      
      if self.do_hightlight:
        self.canvas_wrapper.highlight([ precanc_pos, file_anag_pos, file_price_pos, elab_pos, close_pos ])
        time.sleep( 4 )
        self.canvas_wrapper.highlight([])
      
      self.downloads.clean()
      
      time.sleep(1)
      self.canvas_wrapper.click(precanc_pos)
      time.sleep(1)
      
      self.canvas_wrapper.click(file_anag_pos)
      time.sleep(1)
      self.keyword.send_backspace( 50 )
      self.keyword.send_characters('articolo_1.csv')
      time.sleep(2)
      
      self.canvas_wrapper.click(file_price_pos)
      time.sleep(1)
      self.canvas_wrapper.click(file_price_pos)

      time.sleep(1)
      self.keyword.send_backspace( 50 )
      self.keyword.send_characters('articolo_5.csv')
      time.sleep(1)
      self.canvas_wrapper.click(elab_pos)
      time.sleep(2)
      self.canvas_wrapper.click(elab_pos)
      time.sleep(2)
      
      self.canvas_wrapper.init_text_data()
      
      continue_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*Cancella .. file.*$", "Cancella")
      continue_pos['center']['x'] = continue_pos['center']['x'] - 10

      for i in range(5):
        if self.do_hightlight:
          self.canvas_wrapper.highlight([ continue_pos ])
          time.sleep( 2 )
          self.canvas_wrapper.highlight([])
        time.sleep(1)
        self.canvas_wrapper.click( continue_pos )
      time.sleep(1)
      
      self.canvas_wrapper.init_text_data()
      self.canvas_wrapper.wait_for_line( self.ARCHIVE_COMPUTATION_MAX_SECONDS, r"^.*messaggi Continua$" )
      accept_btn_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*messaggi Continua$", "Continua")
      
      if self.do_hightlight:
        self.canvas_wrapper.highlight([ accept_btn_pos ])
        time.sleep( 2 )
        self.canvas_wrapper.highlight([])
      
      time.sleep(1)
      self.canvas_wrapper.click( accept_btn_pos )
      time.sleep(1)
      
      downloaded = self.downloads.wait_for_download(expected_files=2, timeout_sec=120, poll_interval=5)
      self.logger.info(f"Downloaded files: {downloaded}")
      self.downloads.mv_download_by_name( "articolo_1.csv", anag_archive_dest_file )
      self.downloads.mv_download_by_name( "articolo_5.csv", prices_archive_dest_file )
      
      self.canvas_wrapper.click( close_pos )
      time.sleep(1)
      
      
    except Exception as e:
      self.logger.warn(f"An error occurred during articles archive export: {e}")
    
      
      
    