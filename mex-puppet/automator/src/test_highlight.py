import os
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

from utils.CanvasWrapper import CanvasWrapper
from utils.Prompter import Prompter
from utils.Logger import Logger


TEST_HTML_PATH = "/tmp/mex-puppet/test_canvas_9u30k3ne.html"
TEST_IMAGE_NAME = "canvas_9u30k3ne.png"


def create_test_html():
  """
  Creates a local HTML page with a <canvas> element that renders
  /tmp/mex-puppet/canvas_9u30k3ne.png so CanvasWrapper can be tested offline.
  """
  html_content = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>CanvasWrapper Highlight Test</title>
  <style>
    body {{ margin: 0; padding: 0; background: #1e1e1e; }}
    canvas {{ display: block; }}
  </style>
</head>
<body>
  <canvas id="viewgroup_view_s:1-el:screen_container"></canvas>
  <script>
    const canvas = document.getElementById("viewgroup_view_s:1-el:screen_container");
    const ctx = canvas.getContext("2d");
    window.lastCanvasClick = null;
    canvas.addEventListener("click", function(e) {{
      window.lastCanvasClick = {{ x: e.offsetX, y: e.offsetY, clientX: e.clientX, clientY: e.clientY }};
      console.log("Canvas clicked at:", window.lastCanvasClick);
    }});
    const img = new Image();
    img.onload = function() {{
      canvas.width = img.width;
      canvas.height = img.height;
      ctx.drawImage(img, 0, 0);

      // Simulate an active clipping region left by a canvas UI framework
      // to verify that highlight() resets clip state properly before drawing.
      ctx.beginPath();
      ctx.rect(0, 0, 10, 10);
      ctx.clip();

      canvas.setAttribute("data-loaded", "true");
    }};
    img.src = "{TEST_IMAGE_NAME}";
  </script>
</body>
</html>
"""
  with open(TEST_HTML_PATH, "w", encoding="utf-8") as f:
    f.write(html_content)
  return f"file://{TEST_HTML_PATH}"


def main():
  image_path = f"/tmp/mex-puppet/{TEST_IMAGE_NAME}"
  if not os.path.exists(image_path):
    raise FileNotFoundError(f"Test image not found at {image_path}")

  test_url = create_test_html()
  prompter = Prompter()
  logger = Logger(prompter)

  driver = None
  try:
    prompter.print("Starting Firefox for local canvas test ...")
    driver = webdriver.Firefox()

    prompter.print(f"Loading test page: {test_url}")
    driver.get(test_url)

    # Wait until the PNG image has been drawn onto the <canvas>
    WebDriverWait(driver, 10).until(
      lambda d: d.find_element(By.ID, "viewgroup_view_s:1-el:screen_container").get_attribute("data-loaded") == "true"
    )

    screen_canvas_locator = (By.XPATH, "//canvas[@id='viewgroup_view_s:1-el:screen_container']")
    canvas_wrapper = CanvasWrapper(driver, screen_canvas_locator, logger)

    prompter.print("Running OCR on the canvas ...")
    canvas_wrapper.init_text_data()

    line_pos = canvas_wrapper.get_line_position(r"^Livello di gestione temporaneo per questa sessione$")
    longest_line_pos = canvas_wrapper.get_line_position(r"^E.*consigliabile definire il livello di gestione in .Configurazione utenti.$")
    roles_dropdown_click = {
      'x': longest_line_pos['left'] + longest_line_pos['width'] + 50,
      'y': longest_line_pos['center']['y']
    }
    word_pos = canvas_wrapper.get_word_position_inside_line(r"^V? ?Continua ?X? ?Chiudi$", "Continua")

    prompter.print(f"Matched line: {line_pos}")
    prompter.print(f"Matched word: {word_pos}")
    prompter.print(f"Point only (roles_dropdown_click): {roles_dropdown_click}")

    prompter.print("Highlighting matched areas and point on the last screenshot ...")
    canvas_wrapper.highlight([line_pos, longest_line_pos, roles_dropdown_click, word_pos])

    prompter.print(f"Simulating user click on 'Continua' center: {word_pos['center']} ...")
    canvas_wrapper.click(word_pos["center"])
    recorded_click = driver.execute_script("return window.lastCanvasClick;")
    prompter.print(f"Canvas received click event at: {recorded_click}")

    prompter.print(f"Modified screenshot saved at: {canvas_wrapper._last_screenshot}")
    prompter.prompt("Inspect the Firefox window in noVNC or check the saved screenshot. Press ENTER to close.")

  finally:
    if driver:
      driver.quit()


if __name__ == "__main__":
  main()
