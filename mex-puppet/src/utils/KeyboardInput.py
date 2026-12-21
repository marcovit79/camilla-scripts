from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys


class KeyboardInput:

  def __init__( self, driver, logger ):
    self.driver = driver
    self.logger = logger

  def send_characters( self, characters ):
    self.logger.debug(f"Sending characters: {characters}")
    ActionChains(self.driver).send_keys(characters).perform()
    return True

  def send_delete( self, count=1 ):
    return self.send_characters(Keys.DELETE * count)

  def send_backspace( self, count=1 ):
    return self.send_characters(Keys.BACKSPACE * count)
  
  def send_enter( self, count=1 ):
    return self.send_characters(Keys.ENTER * count)

  def send_f6( self, count=1 ):
    return self.send_characters(Keys.F6 * count)
