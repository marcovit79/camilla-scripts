from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

class LoginPage:
  """
  Page Object Model for the Passepartout Live (passgo.cloud) login page.
  """

  # --- 1. Locators ---
  DOMAIN_INPUT = (By.XPATH, "(//input[@name='demetra'])")
  USERNAME_INPUT = (By.XPATH, "(//input[@name='urania'])")
  PASSWORD_INPUT = (By.XPATH, "(//input[@name='pasifae'])")
  LOGIN_BUTTON = (By.CSS_SELECTOR, "input[type='submit']#login")

  def __init__(self, driver, logger, wait_seconds = 10):
    self.driver = driver
    self.logger = logger
    self.wait = WebDriverWait(self.driver, wait_seconds)
    self.url = "https://passgo.cloud"

  # --- 2. Page Actions ---
  def load(self):
    self.driver.get(self.url)
    # Wait for the domain input to ensure the page has loaded
    self.wait.until(EC.presence_of_element_located(self.DOMAIN_INPUT))

  def enter_domain(self, domain_text):
    domain_field = self.wait.until(EC.element_to_be_clickable(self.DOMAIN_INPUT))
    domain_field.clear()
    domain_field.send_keys(domain_text)

  def enter_username(self, username_text):
    username_field = self.wait.until(EC.element_to_be_clickable(self.USERNAME_INPUT))
    username_field.clear()
    username_field.send_keys(username_text)
  
  def enter_password(self, password_text):
    password_field = self.wait.until(EC.element_to_be_clickable(self.PASSWORD_INPUT))
    password_field.clear()
    password_field.send_keys(password_text)

  def click_login(self):
    login_btn = self.wait.until(EC.element_to_be_clickable(self.LOGIN_BUTTON))
    login_btn.click()

  # --- 3. High-Level Workflows ---
  def fill_form(self, domain, username):
    self.enter_domain(domain)
    self.enter_username(username)

  def get_error_message(self):
    """Retrieves login error message text if authentication fails."""
    try:
        error_element = self.wait.until(EC.visibility_of_element_located(self.ERROR_MESSAGE))
        return error_element.text
    except:
        return None
