import time
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.common.by import By

from pages.LoginPage import LoginPage
from pages.ChooseRolePage import ChooseRolePage
from pages.MenuBar import MenuBar
from pages.PrintInventoryPage import PrintInventoryPage
from pages.ExportArticlesArchivePage import ExportArticlesArchivePage
from pages.ExportAliasArchivePage import ExportAliasArchivePage
from pages.ExportFornitoriArchivePage import ExportFornitoriArchivePage
from utils.Prompter import Prompter
from utils.CanvasWrapper import CanvasWrapper
from utils.KeyboardInput import KeyboardInput
from utils.RtfInventoryParser import RtfInventoryParser
from utils.Logger import Logger
from generators.ArticlesGenerator import ArticlesGenerator
from generators.CreateArticles import CreateArticles

class MexalPuppet:

  def __init__(self, logger, dest_folder):
    self.logger = logger
    self.start_firefox()
    self.dest_folder = dest_folder

  
  def start_firefox(self):
    self.logger.info("Initializing local Firefox instance inside Docker...")
    options = Options()
    options.set_preference("general.useragent.override", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36")
    options.set_preference("browser.download.alwaysOpenPanel", False)
  
    # Start the browser (Geckodriver is in /usr/local/bin so it will be found automatically)
    self.logger.info("Starting Firefox, ...")
    self.driver = webdriver.Firefox(options=options)
    self.logger.info(" ... Success!")

  
  def go_to_login_page(self):
    try:
      ### FILL LOGIN WINDOW
      self.logger.info("Go to the login page ...")
      self.login_page = LoginPage(self.driver, self.logger)
      self.login_page.load()
      self.logger.info(" ... Success!")
      
      self.logger.info("Start login process ...")
      self.login_page.fill_form("camillaemporio", "MARCOV")
    except Exception as e:
      self.logger.error(f"An error occurred: {e}")


  def do_login_and_choose_role(self):
    try:
      ### LOGIN PROCESS
      self.login_page.click_login()
      self.logger.info(" ... logging ended!")

      ### ROLE SELECTION PROCESS
      self.logger.info("Wait for role selection window ...")
      self.choose_role_window = ChooseRolePage(self.driver, self.logger)
    
      if self.choose_role_window.wait_page_loading(): 
        self.logger.info(" ... window detected, choose role ...")
        self.choose_role_window.select_role("A")
        self.choose_role_window.click_ok()
        self.logger.info(" ... role chosed!")
      else:
        self.logger.info(" ... window NOT FOUND!!")
      time.sleep(2)
    except Exception as e:
      self.logger.error(f"An error occurred: {e}")


  def export_inventario(self, ref_date = None):
    try:
      if not ref_date:
        ref_date = datetime.now()
      
      ref_date_str = ref_date.strftime("%Y%m%d")
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      inventory_dest_file = f"{self.dest_folder}/inventory_{ref_date_str}_{ts_str}.rtf"
      
      ### INIT MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)

      ### INVENTARIO EXPORT PROCESS 
      self.menu_bar.select_command(r"^Magazzino$", [r"^Stampe$", r"^Stampa inventario$"])
      self.print_inventory_page = PrintInventoryPage( self.driver, self.logger )
      self.print_inventory_page.export_inventory( r"^.*ventario Articoli .*ARTM$", inventory_dest_file, ref_date)
      time.sleep(1)
      RtfInventoryParser.convert_to_csv( inventory_dest_file )
      time.sleep(2)
      self.menu_bar.reinit()
      time.sleep(2)
    except Exception as e:
      self.logger.error(f"An error occurred: {e}")

  def export_archivi_articoli(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      anag_archive_dest_file = f"{self.dest_folder}/articles_1_anag_{ts_str}.csv"
      prices_archive_dest_file = f"{self.dest_folder}/articles_5_prices_{ts_str}.csv"
      
      ### USE MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.select_command(r"^Servizi$", [r"^Trasferimento archivi$", r"^Export CSV.*$", r"^Export articoli CSV$"])
      
      ### FINESTRA ESPORTAZIONE ARCHIVIO ARTICOLI
      self.export_articles_archive_page = ExportArticlesArchivePage( self.driver, self.logger )
      self.export_articles_archive_page.export_archive( anag_archive_dest_file, prices_archive_dest_file )
      
      time.sleep(1)
      self.menu_bar.reinit()
      time.sleep(1)
      
    except Exception as e:
      self.logger.error(f"An error occurred: {e}")

  def export_archivi_alias(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      alias_dest_file = f"{self.dest_folder}/alias_articles_{ts_str}.csv"
      
      ### USE MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.select_command(r"^Servizi$", [r"^Trasferimento archivi$", r"^Export CSV.*$", r"^Export codici alias CSV$"])
      
      ### FINESTRA ESPORTAZIONE ARCHIVIO ARTICOLI
      self.export_alias_archive_page = ExportAliasArchivePage( self.driver, self.logger )
      self.export_alias_archive_page.export_archive( alias_dest_file )
      
      time.sleep(1)
      self.menu_bar.reinit()
      time.sleep(1)
      
    except Exception as e:
      self.logger.error(f"An error occurred: {e}")

  def export_archivi_fornitori(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      fornitori_dest_file = f"{self.dest_folder}/suppliers_{ts_str}.csv"
      
      ### USE MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.select_command(r"^Servizi$", [r"^Trasferimento archivi$", r"^Export CSV.*$", r"^Export rubrica piano dei conti CSV$"])
      
      ### FINESTRA ESPORTAZIONE ARCHIVIO ARTICOLI
      self.export_alias_archive_page = ExportFornitoriArchivePage( self.driver, self.logger )
      self.export_alias_archive_page.export_archive( "F", fornitori_dest_file )
      
      time.sleep(1)
      self.menu_bar.reinit()
      time.sleep(1)
      
    except Exception as e:
      self.logger.error(f"An error occurred: {e}")
  
  def generate_articles_xlsx(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      articoli_template_file = f"{self.dest_folder}/Template_Articoli_{ts_str}.xlsx"
      
      ### USE GENERATOR
      generator = ArticlesGenerator( self.logger )
      generator.download_template( articoli_template_file )
      time.sleep(1)

      creator = CreateArticles( self.logger )
      creator.main( [self.dest_folder], modello_path=articoli_template_file )
      
    except Exception as e:
      self.logger.error(f"An error occurred: {e}")

