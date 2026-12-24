import time

from selenium.webdriver.common.by import By
from utils.KeyboardInput import KeyboardInput
from utils.CanvasWrapper import CanvasWrapper
from utils.DownloadManager import DownloadManager


class PrintWarehouseJournalPage:
  
  WINDOW_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='window_1']")
  WINDOW_CANVAS_2_LOCATOR = (By.XPATH, "//canvas[@id='window_2']")
  WINDOW_CANVAS_3_LOCATOR = (By.XPATH, "//canvas[@id='window_3']")
  INVENTORY_COMPUTATION_MAX_SECONDS = 180

  def __init__(self, driver, logger, hightlight = True, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.do_hightlight = hightlight
    self.canvas_wrapper = CanvasWrapper( self.driver, self.WINDOW_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.canvas_wrapper_2 = CanvasWrapper( self.driver, self.WINDOW_CANVAS_2_LOCATOR, self.logger, wait_seconds)
    self.canvas_wrapper_3 = CanvasWrapper( self.driver, self.WINDOW_CANVAS_3_LOCATOR, self.logger, wait_seconds)
    self.keyword = KeyboardInput(self.driver, self.logger)
    self.downloads = DownloadManager(self.logger)


  def export_warehouse_journal( self, dest_file_path, from_date, to_date ):
    time.sleep( 15 )
    
    self.canvas_wrapper.init_text_data()
    type_pos = self.canvas_wrapper.get_word_position_inside_line( "^.*GIORMAG.*$", "GIORMAG" )
    button_pos = self.canvas_wrapper.get_word_position_inside_line( "^.*Seleziona.*$", "Seleziona" )
      
    if self.do_hightlight:
      self.canvas_wrapper.highlight([ type_pos, button_pos ])
      time.sleep( 2 )
      self.canvas_wrapper.highlight([])
    
    time.sleep(1)
    self.canvas_wrapper.click( type_pos )
    time.sleep(2)
    self.canvas_wrapper.click( button_pos )

    time.sleep(1)
    self.canvas_wrapper.init_text_data()
    close_button_pos = self.canvas_wrapper.get_close_button_position()
    options_button_pos = { "x": close_button_pos['center']['x'] + 50, "y": close_button_pos['center']['y'] }
    print_button_pos = self.canvas_wrapper.get_line_position_by_index( "^.*Stampa.*$", case_sensitive = False, occurrences = 5, index = 4 )
    
    if self.do_hightlight:
      self.canvas_wrapper.highlight([ close_button_pos, options_button_pos, print_button_pos ])
      time.sleep( 2 )
      self.canvas_wrapper.highlight([])
    
    time.sleep(1)
    self.canvas_wrapper.click( options_button_pos )
    time.sleep(1)
    self.keyword.send_f6()

    time.sleep(1)
    self.canvas_wrapper_2.init_text_data()
    line_pos = self.canvas_wrapper_2.get_line_position_by_index( "^.*Dal periodo .*Al periodo.*$", 0, 2 )
    from_pos = { "y": line_pos['center']['y'], "x": 150 }
    to_pos = { "y": line_pos['center']['y'], "x": 400 }
    ok_button_pos = self.canvas_wrapper_2.get_word_position_inside_line( "^Calendario .*ok.*$", ".?ok" )
    
    if self.do_hightlight:
      self.canvas_wrapper_2.highlight([ from_pos, to_pos, ok_button_pos ])
      time.sleep( 2 )
      self.canvas_wrapper_2.highlight([])

    time.sleep(1)
    self.canvas_wrapper_2.click( from_pos )
    time.sleep(1)
    self.keyword.send_characters( from_date.strftime("%d/%m/%Y") )
    time.sleep(1)
    self.canvas_wrapper_2.click( to_pos )
    time.sleep(1)
    self.keyword.send_characters( to_date.strftime("%d/%m/%Y") )
    time.sleep(1)
    self.canvas_wrapper_2.click( ok_button_pos )
    
    time.sleep(2)
    self.canvas_wrapper.click( print_button_pos )
    
    time.sleep(12)
    self.canvas_wrapper_3.init_text_data()
    word_pos = self.canvas_wrapper_3.get_word_position_inside_line( r"^Word.*$", r"Word" )
    esegui_pos = self.canvas_wrapper_3.get_word_position_inside_line( r"^.*Esegui$", r"Esegui", case_sensitive = False )

    if self.do_hightlight:
      self.canvas_wrapper_3.highlight([ word_pos, esegui_pos ])
      time.sleep( 3 )
      self.canvas_wrapper_3.highlight([])
    
    time.sleep(1)
    self.canvas_wrapper_3.click( word_pos )
    time.sleep(1)
    self.canvas_wrapper_3.click( esegui_pos )
    time.sleep( 2 )
    downloaded = self.downloads.wait_for_download(timeout_sec=120, poll_interval=5)
    self.logger.info(f"Downloaded files: {downloaded}")
    time.sleep( 2 )
    self.downloads.move_last_download( dest_file_path )
    self.canvas_wrapper.click(close_button_pos)
    time.sleep( 1 )

