import os
import time
import duckdb
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.common.by import By

from pages.LoginPage import LoginPage
from pages.ChooseRolePage import ChooseRolePage
from pages.MenuBar import MenuBar
from pages.PrintInventoryPage import PrintInventoryPage
from utils.Prompter import Prompter
from utils.CanvasWrapper import CanvasWrapper
from utils.KeyboardInput import KeyboardInput
from utils.Logger import Logger
from MexalPupet import MexalPuppet
from Gui import Gui


def main():
  base_download_dir = os.environ.get("DOWNLOAD_DIR", "").strip()
  if not base_download_dir:
    raise ValueError("Environment variable DOWNLOAD_DIR must be set.")

  startup_date = datetime.now().strftime("%Y-%m-%d")
  download_dir = os.path.join(base_download_dir, startup_date)
  os.makedirs(download_dir, exist_ok=True)

  prompter = Prompter()
  logger = Logger(prompter)

  db_connection = duckdb.connect(":memory:")
  db_connection.execute("CALL start_ui_server();")
  
  cmd = MexalPuppet( logger, download_dir, db_connection )
  gui = Gui( cmd )
  gui.start_mainloop()

if __name__ == "__main__":
  main()
