import time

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
  prompter = Prompter()
  logger = Logger(prompter)
  
  cmd = MexalPuppet( logger, "/app/downloaded" )
  gui = Gui( cmd )
  gui.start_mainloop()

if __name__ == "__main__":
  main()
