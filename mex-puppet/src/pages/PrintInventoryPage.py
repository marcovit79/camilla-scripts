import time

from selenium.webdriver.common.by import By
from utils.KeyboardInput import KeyboardInput
from utils.CanvasWrapper import CanvasWrapper
from utils.DownloadManager import DownloadManager


class PrintInventoryPage:
  
  WINDOW_CANVAS_LOCATOR = (By.XPATH, "//canvas[@id='window_1']")
  INVENTORY_COMPUTATION_MAX_SECONDS = 180

  def __init__(self, driver, logger, hightlight = True, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.do_hightlight = hightlight
    self.canvas_wrapper = CanvasWrapper( self.driver, self.WINDOW_CANVAS_LOCATOR, self.logger, wait_seconds)
    self.keyword = KeyboardInput(self.driver, self.logger)
    self.downloads = DownloadManager(self.logger)


  def export_inventory( self, type_string, dest_file_path, ref_date ):
    time.sleep( 2 )
    try:
      self.canvas_wrapper.init_text_data()
      type_pos = self.canvas_wrapper.get_line_position( type_string )
      button_pos = self.canvas_wrapper.get_word_position_inside_line( "^.*Seleziona ?X? ?Chiudi$", "Seleziona", case_sensitive = False )
        
      if self.do_hightlight:
        self.canvas_wrapper.highlight([ type_pos, button_pos ])
        time.sleep( 2 )
        self.canvas_wrapper.highlight([])
      
      time.sleep(1)
      self.canvas_wrapper.click( type_pos )
      time.sleep(1)
      self.canvas_wrapper.click( button_pos )

      time.sleep( 2 )
      self.canvas_wrapper.init_text_data()

      tipo_articolo_y_pos = self.canvas_wrapper.get_word_position_inside_line( "^Tipo articolo Merci/Lavorazione$", "Merci" )
      x_ref = tipo_articolo_y_pos['left'] - 20
      tipo_articolo_select_pos = { 'x': x_ref, 'y': tipo_articolo_y_pos['center']['y'] }

      includi_precaricati_y_pos = self.canvas_wrapper.get_word_position_inside_line( "^Includi precancellati Figli precancellati$", "Figli" )
      precancellati_select_pos = { 'x': x_ref, 'y': includi_precaricati_y_pos['center']['y'] }

      print_opt_pos = self.canvas_wrapper.get_line_position(r"^Opzioni stampa")
      stampa_ext_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*st.mp. X Chiudi$", r"st.mp." )
      close_ext_pos = self.canvas_wrapper.get_word_position_inside_line( r"^.*st.mp. X Chiudi$", r"Chiudi" )
      
      if self.do_hightlight:
        self.canvas_wrapper.highlight([ tipo_articolo_select_pos, precancellati_select_pos, print_opt_pos, stampa_ext_pos, close_ext_pos ])
        time.sleep( 5 )
        self.canvas_wrapper.highlight([])
      
      self.canvas_wrapper.click(tipo_articolo_select_pos)
      time.sleep( 1 )
      self.keyword.send_characters('A')
      time.sleep( 2 )
      self.canvas_wrapper.click(precancellati_select_pos)
      time.sleep( 2 )
      self.canvas_wrapper.click(print_opt_pos)
      time.sleep( 2 )

      self.canvas_wrapper.init_text_data()
      esistenza_pos = self.canvas_wrapper.get_word_position_inside_line( "^Sconti .*Con esistenza.*$", "esistenz" )
      esistenza_pos['center']['x'] = esistenza_pos['center']['x'] + 150
      data_rif_pos = self.canvas_wrapper.get_word_position_inside_line( "^.*Elabora alla data.*$", "data" )
      data_rif_pos['center']['x'] = data_rif_pos['left'] + data_rif_pos['width'] + 70

      inner_ok_pos = self.canvas_wrapper.get_word_position_inside_line( "^.*Ok X Annulla$", "Ok" )
      
      if self.do_hightlight:
        self.canvas_wrapper.highlight([ esistenza_pos, inner_ok_pos, data_rif_pos ])
        time.sleep( 2 )
        self.canvas_wrapper.highlight([])
      
      self.canvas_wrapper.click(esistenza_pos)
      time.sleep( 1 )
      self.keyword.send_backspace( 10 )
      self.keyword.send_characters('T')
      time.sleep( 2 )
      self.canvas_wrapper.click(data_rif_pos)
      time.sleep( 1 )
      self.keyword.send_characters( ref_date.strftime("%d/%m/%Y") )
      time.sleep( 2 )
      self.canvas_wrapper.click(inner_ok_pos)
      time.sleep( 2 )
      self.canvas_wrapper.click(stampa_ext_pos)
      time.sleep( 2 )
      
      self.canvas_wrapper.init_text_data()
      self.canvas_wrapper.wait_for_line( self.INVENTORY_COMPUTATION_MAX_SECONDS, r"^Word Excel Pdf stampanti.*$" )
      word_pos = self.canvas_wrapper.get_word_position_inside_line( r"^Word Excel Pdf stampanti.*$", r"Word" )
      esegui_pos = self.canvas_wrapper.get_word_position_inside_line( r"^Predefinita Predefinita Predefinita Altre Esegui x Non$", r"Esegui" )

      if self.do_hightlight:
        self.canvas_wrapper.highlight([ word_pos, esegui_pos ])
        time.sleep( 3 )
        self.canvas_wrapper.highlight([])
      
      self.canvas_wrapper.click(word_pos)
      time.sleep( 2 )
      self.downloads.clean()
      self.canvas_wrapper.click(esegui_pos)
      time.sleep( 2 )
      downloaded = self.downloads.wait_for_download(timeout_sec=120, poll_interval=5)
      self.logger.info(f"Downloaded files: {downloaded}")
      time.sleep( 2 )
      self.downloads.move_last_download( dest_file_path )
      self.canvas_wrapper.click(close_ext_pos)
      time.sleep( 1 )
      
    except Exception as e:
      self.logger.warn(f"An error occurred selecting inventory printing type {type_string}: {e}")
    
      
      
    