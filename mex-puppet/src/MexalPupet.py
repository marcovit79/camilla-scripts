import calendar
import os
import tempfile
import time
import zipfile
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.common.by import By

from pages.LoginPage import LoginPage
from pages.ChooseRolePage import ChooseRolePage
from pages.ChooseCompanyPage import ChooseCompanyPage
from pages.MenuBar import MenuBar
from pages.PrintInventoryPage import PrintInventoryPage
from pages.PrintWarehouseJournalPage import PrintWarehouseJournalPage
from pages.PrintArticlesNaturePage import PrintArticlesNaturePage
from pages.PrintArticlesCategoriesPage import PrintArticlesCategoriesPage
from pages.ExportArticlesArchivePage import ExportArticlesArchivePage
from pages.ExportAliasArchivePage import ExportAliasArchivePage
from pages.ExportFornitoriArchivePage import ExportFornitoriArchivePage
from utils.Prompter import Prompter
from utils.CanvasWrapper import CanvasWrapper
from utils.KeyboardInput import KeyboardInput
from utils.RtfInventoryParser import RtfInventoryParser
from utils.RtfWarehouseJournalParser import RtfWarehouseJournalParser
from utils.RtfArticlesNatureParser import RtfArticlesNatureParser
from utils.RtfArticlesCategoriesParser import RtfArticlesCategoriesParser
from utils.Logger import Logger
from utils.TelegramBoot import TelegramBoot
from utils.TmpDirCleaner import TmpDirCleaner
from generators.ArticlesGenerator import ArticlesGenerator
from generators.CreateArticles import CreateArticles

class MexalPuppet:

  def __init__(self, logger, base_download_dir, download_dir=None, raise_on_error=False):
    self.logger = logger
    self._raise_on_error = bool(raise_on_error)
    self._base_download_dir = self._validate_base_download_dir(base_download_dir)
    os.makedirs(self._base_download_dir, exist_ok=True)
    self._download_dir = None
    self.driver = None

    initial_dir = (
      download_dir
      if download_dir is not None
      else datetime.now().strftime("%Y-%m-%d")
    )
    self.set_download_dir(initial_dir, create=True)
    self.start_firefox()

  def _handle_error(self, exc):
    self.logger.error(f"An error occurred: {exc}")
    if self._raise_on_error:
      raise exc

  def is_browser_alive(self):
    driver = getattr(self, "driver", None)
    if driver is None:
      return False
    service = getattr(driver, "service", None)
    proc = getattr(service, "process", None) if service is not None else None
    if proc is not None:
      return proc.poll() is None
    return True

  def close(self):
    driver = getattr(self, "driver", None)
    if driver is not None:
      try:
        driver.quit()
      except Exception as exc:
        if self.logger:
          self.logger.warn(f"Error closing Firefox browser: {exc}")
      finally:
        self.driver = None

  def _is_browser_session_responsive(self):
    if not self.is_browser_alive():
      return False
    try:
      handles = self.driver.window_handles
      return bool(handles)
    except Exception:
      return False

  def reopen_browser_if_needed(self):
    try:
      if self._is_browser_session_responsive():
        self.logger.info("Firefox browser is already open and available.")
        return False

      self.logger.warn("Firefox browser is not available; reopening ...")
      self.close()
      self.start_firefox()
      return True
    except Exception as e:
      self._handle_error(e)
      return False

  @staticmethod
  def _validate_base_download_dir(base_download_dir):
    if not isinstance(base_download_dir, str) or not base_download_dir.strip():
      raise ValueError("base_download_dir must be a non-empty path.")
    if "\x00" in base_download_dir:
      raise ValueError("base_download_dir must not contain null bytes.")
    base_real = os.path.realpath(os.path.abspath(base_download_dir.strip()))
    if os.path.exists(base_real) and not os.path.isdir(base_real):
      raise ValueError(f"base_download_dir is not a directory: '{base_real}'.")
    return base_real

  @property
  def base_download_dir(self):
    return self._base_download_dir

  @property
  def download_dir(self):
    return self._download_dir

  @download_dir.setter
  def download_dir(self, target_dir):
    self.set_download_dir(target_dir)

  @property
  def dest_folder(self):
    """Backwards-compatible alias for `download_dir`."""
    return self._download_dir

  @dest_folder.setter
  def dest_folder(self, target_dir):
    self.set_download_dir(target_dir)

  def _resolve_child_download_dir(self, target_dir):
    if not isinstance(target_dir, str) or not target_dir.strip():
      raise ValueError("download_dir must be a non-empty path.")
    cleaned = target_dir.strip()
    if "\x00" in cleaned:
      raise ValueError("download_dir must not contain null bytes.")

    candidate = (
      cleaned
      if os.path.isabs(cleaned)
      else os.path.join(self._base_download_dir, cleaned)
    )
    target_real = os.path.realpath(os.path.abspath(candidate))

    try:
      common = os.path.commonpath([self._base_download_dir, target_real])
    except ValueError as exc:
      raise ValueError(
        f"download_dir '{target_dir}' must be a child of base_download_dir '{self._base_download_dir}'."
      ) from exc

    if common != self._base_download_dir or target_real == self._base_download_dir:
      raise ValueError(
        f"download_dir '{target_dir}' (resolved to '{target_real}') must be a strict "
        f"subdirectory of base_download_dir '{self._base_download_dir}'."
      )

    if os.path.exists(target_real) and not os.path.isdir(target_real):
      raise ValueError(f"download_dir points to an existing file: '{target_real}'.")

    return target_real

  def set_download_dir(self, target_dir, create=True):
    resolved = self._resolve_child_download_dir(target_dir)
    if create:
      os.makedirs(resolved, exist_ok=True)
    self._download_dir = resolved
    if self.logger:
      self.logger.info(f"Download directory set to '{self._download_dir}'.")
    return self._download_dir

  def set_download_subdir(self, subdir, create=True):
    if not isinstance(subdir, str) or not subdir.strip():
      raise ValueError("subdir must be a non-empty relative path.")
    cleaned = subdir.strip()
    if os.path.isabs(cleaned):
      raise ValueError(
        f"subdir '{subdir}' must be a relative path under base_download_dir."
      )
    return self.set_download_dir(cleaned, create=create)

  def reset_download_dir(self, ref_date=None, create=True):
    date_obj = ref_date if ref_date is not None else datetime.now()
    return self.set_download_subdir(date_obj.strftime("%Y-%m-%d"), create=create)

  def get_download_subdir(self):
    return os.path.relpath(self._download_dir, self._base_download_dir)

  
  def start_firefox(self):
    self.logger.info("Initializing local Firefox instance inside Docker...")
    options = Options()
    options.set_preference("general.useragent.override", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36")
    options.set_preference("browser.download.alwaysOpenPanel", False)
  
    # Start the browser (Geckodriver is in /usr/local/bin so it will be found automatically)
    self.logger.info("Starting Firefox, ...")
    self.driver = webdriver.Firefox(options=options)
    pos = self.driver.get_window_position()
    self.driver.set_window_position(pos["x"] + 100, pos["y"])
    self.logger.info(" ... Success!")

  
  def go_to_login_page(self):
    try:
      ### FILL LOGIN WINDOW
      self.logger.info("Go to the login page ...")
      self.login_page = LoginPage(self.driver, self.logger)
      self.login_page.load()
      self.logger.info(" ... Success!")
      
      self.logger.info("Start login process ...")
      self.login_page.fill_form("camillaemporio", os.getenv("MEXAL_USERNAME", ""))
      pwd = os.getenv("MEXAL_PASSWORD")
      if pwd:
        self.login_page.enter_password( pwd )
    except Exception as e:
      self._handle_error(e)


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
        self.choose_role_window.select_role("S") # Solution
        self.choose_role_window.click_ok()
        self.logger.info(" ... role chosed!")
        self.choose_role_window.clean_main_menu()
        time.sleep(2)
        self.menu_bar = MenuBar(self.driver, self.logger)
        self.menu_bar.reinit()
      else:
        self.logger.info(" ... window NOT FOUND!!")
      time.sleep(2)
    except Exception as e:
      self._handle_error(e)

  def do_logout(self):
    try:
      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.reinit()
      self.menu_bar.select_command( None, ["^Fine lavoro$"])

      keyboard = KeyboardInput(self.driver, self.logger)
      keyboard.send_enter()

    except Exception as e:
      self._handle_error(e)
  
  def choose_year(self, year = None):
    try:
      if not year:
        year = datetime.now().year

      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.reinit()
      self.menu_bar.select_command( None, ["^.*Apertura azienda$"])

      choose_company_page = ChooseCompanyPage( self.driver, self.logger )
      choose_company_page.choose_company_year( r"^.*CAMILLA EMPORIO DI COMUNITA.*$", year )

      self.menu_bar.reinit()
      
    except Exception as e:
      self._handle_error(e)

  def export_inventario(self, ref_date = None):
    try:
      if not ref_date:
        ref_date = datetime.now()
      
      ref_date_str = ref_date.strftime("%Y%m%d")
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      inventory_dest_file = os.path.join(self.download_dir, f"inventory_{ref_date_str}_{ts_str}.rtf")
      
      ### INIT MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)

      ### INVENTARIO EXPORT PROCESS 
      self.menu_bar.select_command(r"^Magazzino$", [r"^Stampe$", r"^Stampa inventario$"])
      self.print_inventory_page = PrintInventoryPage( self.driver, self.logger )
      self.print_inventory_page.export_inventory( inventory_dest_file, ref_date)
      time.sleep(1)
      RtfInventoryParser.convert_to_csv( inventory_dest_file )
      time.sleep(2)
      self.menu_bar.reinit()
      time.sleep(2)
    except Exception as e:
      self._handle_error(e)
  
  def export_warehouse_journal(self, ref_date = None, all_month = False):
    try:
      now = datetime.now()
      if not ref_date:
        ref_date = now
      elif not isinstance(ref_date, datetime):
        ref_date = datetime(ref_date.year, ref_date.month, ref_date.day)
      
      if all_month:
        start_date = ref_date.replace(day=1)
        last_day = calendar.monthrange(ref_date.year, ref_date.month)[1]
        month_end = ref_date.replace(day=last_day)
        end_date = month_end if month_end.date() <= now.date() else now
        if start_date.date() > end_date.date():
          raise ValueError(
            f"Reference month {start_date.strftime('%Y-%m')} is in the future "
            f"(today is {now.strftime('%Y-%m-%d')})."
          )
      else:
        start_date = ref_date
        end_date = ref_date

      start_date_str = start_date.strftime("%Y%m%d")
      end_date_str = end_date.strftime("%Y%m%d")
      ts_str = now.strftime("%Y-%m-%d_%H-%M")
      warehouse_journal_dest_file = os.path.join(self.download_dir, f"warehouse_journal_{start_date_str}_{end_date_str}_{ts_str}.rtf")
      
      ### INIT MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)

      ### WAREHOUSE JOURNAL EXPORT PROCESS
      self.menu_bar.select_command(r"^Magazzino$", [r"^Stampe$", r"^Stampa movimenti di magazzino$", r"^Stampa giornale di magazzino$"])
      self.print_journal_page = PrintWarehouseJournalPage( self.driver, self.logger )
      self.print_journal_page.export_warehouse_journal( warehouse_journal_dest_file, start_date, end_date)
      time.sleep(1)
      RtfWarehouseJournalParser().convert_to_csv( warehouse_journal_dest_file )
      time.sleep(2)
      self.menu_bar.reinit()
      time.sleep(2)
    except Exception as e:
      self._handle_error(e)

  def export_archivi_articoli(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      anag_archive_dest_file = os.path.join(self.download_dir, f"articles_1_anag_{ts_str}.csv")
      prices_archive_dest_file = os.path.join(self.download_dir, f"articles_5_prices_{ts_str}.csv")
      
      ### USE MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.select_command(r"^Servizi$", [r"^Trasferimento archivi$", r"^Export CS.*$", r"^Export articoli CSV$"])
      
      ### FINESTRA ESPORTAZIONE ARCHIVIO ARTICOLI
      self.export_articles_archive_page = ExportArticlesArchivePage( self.driver, self.logger )
      self.export_articles_archive_page.export_archive( anag_archive_dest_file, prices_archive_dest_file )
      
      time.sleep(1)
      self.menu_bar.reinit()
      time.sleep(1)
      
    except Exception as e:
      self._handle_error(e)

  def export_archivi_alias(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      alias_dest_file = os.path.join(self.download_dir, f"alias_articles_{ts_str}.csv")
      
      ### USE MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.select_command(r"^Servizi$", [r"^Trasferimento archivi$", r"^Export CS.*$", r"^Export codici alias CSV$"])
      
      ### FINESTRA ESPORTAZIONE ARCHIVIO ARTICOLI
      self.export_alias_archive_page = ExportAliasArchivePage( self.driver, self.logger )
      self.export_alias_archive_page.export_archive( alias_dest_file )
      
      time.sleep(1)
      self.menu_bar.reinit()
      time.sleep(1)
      
    except Exception as e:
      self._handle_error(e)

  def export_archivi_fornitori(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      fornitori_dest_file = os.path.join(self.download_dir, f"suppliers_{ts_str}.csv")
      
      ### USE MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.select_command(r"^Servizi$", [r"^Trasferimento archivi$", r"^Export CS.*$", r"^Export rubrica piano dei conti CSV$"])
      
      ### FINESTRA ESPORTAZIONE ARCHIVIO ARTICOLI
      self.export_alias_archive_page = ExportFornitoriArchivePage( self.driver, self.logger )
      self.export_alias_archive_page.export_archive( "F", fornitori_dest_file )
      
      time.sleep(1)
      self.menu_bar.reinit()
      time.sleep(1)
      
    except Exception as e:
      self._handle_error(e)
  
  def export_articles_nature(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      articles_natures_dest_file = os.path.join(self.download_dir, f"articles_natures_{ts_str}.rtf")
      
      ### USE MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.select_command(r"^Magazzino$", [r"^Stampe$", r"^Stampe altre anagrafiche$", r"^Stampa anagrafiche nature$"])

      ### FINESTRA ESPORTAZIONE ARCHIVIO ARTICOLI
      self.export_alias_archive_page = PrintArticlesNaturePage( self.driver, self.logger )
      self.export_alias_archive_page.export_articles_nature( articles_natures_dest_file )
      
      time.sleep(1)
      RtfArticlesNatureParser.convert_to_csv( articles_natures_dest_file )
      time.sleep(1)
      self.menu_bar.reinit()
      time.sleep(1)
    except Exception as e:
      self._handle_error(e)
  
  def export_articles_categories(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      articles_categories_dest_file = os.path.join(self.download_dir, f"articles_categories_{ts_str}.rtf")
      
      ### USE MENU BAR
      self.menu_bar = MenuBar(self.driver, self.logger)
      self.menu_bar.select_command(r"^Magazzino$", [r"^Stampe$", r"^Stampe altre anagrafiche$", r"^Stampa anagrafiche gruppi merceologici$"])

      ### FINESTRA ESPORTAZIONE ARCHIVIO ARTICOLI
      page = PrintArticlesCategoriesPage( self.driver, self.logger )
      page.export_articles_categories( articles_categories_dest_file )
      
      time.sleep(1)
      RtfArticlesCategoriesParser.convert_to_csv( articles_categories_dest_file )
      time.sleep(1)
      self.menu_bar.reinit()
      time.sleep(1)
    except Exception as e:
      self._handle_error(e)
  
  def generate_xlsx_files(self):
    try:
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      articoli_template_file = os.path.join(self.download_dir, f"Template_Articoli_{ts_str}.xlsx")
      
      ### USE GENERATOR
      generator = ArticlesGenerator( self.logger )
      generator.download_template( articoli_template_file )
      time.sleep(1)

      creator = CreateArticles( self.logger )
      creator.main( [self.download_dir], modello_path=articoli_template_file )
    except Exception as e:
      self._handle_error(e)

  def send_reports(self):
    zip_path = None
    try:
      if not self.download_dir or not os.path.isdir(self.download_dir):
        raise FileNotFoundError(f"Download directory not found: {self.download_dir}")

      folder_name = os.path.basename(os.path.normpath(self.download_dir)) or "reports"
      ts_str = datetime.now().strftime("%Y-%m-%d_%H-%M")
      zip_filename = f"reports_{folder_name}_{ts_str}.zip"
      zip_path = os.path.join(tempfile.gettempdir(), zip_filename)

      self.logger.info(f"Zipping download directory '{self.download_dir}' to '{zip_path}' ...")
      file_count = 0
      with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(self.download_dir):
          dirs[:] = sorted(d for d in dirs if d.lower() != "tmp" and not d.startswith("."))
          for fname in sorted(files):
            if fname.lower().endswith(".zip"):
              continue
            full_path = os.path.join(root, fname)
            rel_path = os.path.relpath(full_path, self.download_dir)
            arcname = os.path.join(folder_name, rel_path)
            zf.write(full_path, arcname=arcname)
            file_count += 1

      if file_count == 0:
        self.logger.warn(f"No files found in '{self.download_dir}'; skipping Telegram upload.")
        return

      self.logger.info(f"Created zip archive with {file_count} file(s); sending via TelegramBoot ...")
      bot = TelegramBoot(logger=self.logger)
      bot.send_file(
        zip_path,
        caption=f"mex-puppet reports ({folder_name}, {file_count} files)",
      )
      self.logger.info("Reports sent successfully via Telegram.")
    except Exception as e:
      self._handle_error(e)
    finally:
      if zip_path and os.path.exists(zip_path):
        try:
          os.remove(zip_path)
        except OSError:
          pass

  def send_telegram_message(self, message):
    try:
      bot = TelegramBoot(logger=self.logger)
      bot.send_message(message)
      self.logger.info("Message sent successfully via Telegram.")
    except Exception as e:
      self._handle_error(e)

  def clean_tmp_dir(self, target_dir=None):
    try:
      cleaner = TmpDirCleaner(logger=self.logger)
      return cleaner.clean_tmp_dir(target_dir=target_dir)
    except Exception as e:
      self._handle_error(e)
      return None
