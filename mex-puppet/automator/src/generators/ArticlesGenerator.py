import os
import shutil
import tempfile
import zipfile
from urllib.parse import unquote

import gdown


class ArticlesGenerator:
  """Downloads the Articles Excel template from a Google Drive folder and generates articles reports."""

  TEMPLATE_ENV_VAR = "GDRIVE_LINK_TO_TEMPLATE__ARTICLES"

  def __init__(self, logger=None):
    self.logger = logger

  def _log_info(self, message: str) -> None:
    if self.logger:
      self.logger.info(message)

  def _log_warn(self, message: str) -> None:
    if self.logger:
      self.logger.warn(message)

  def _get_template_url(self) -> str:
    url = os.environ.get(self.TEMPLATE_ENV_VAR, "").strip()
    if not url:
      raise ValueError(f"Environment variable {self.TEMPLATE_ENV_VAR} must be set.")
    return url

  @staticmethod
  def _split_folder_and_filename(template_url: str) -> tuple[str, str]:
    cleaned = template_url.rstrip("/")
    if "/" not in cleaned:
      raise ValueError(
        f"Invalid template URL '{template_url}': expected '<folder_url>/<file_name>'."
      )
    folder_url, raw_file_name = cleaned.rsplit("/", 1)
    file_name = unquote(raw_file_name).strip()
    if not folder_url or not file_name:
      raise ValueError(
        f"Invalid template URL '{template_url}': expected '<folder_url>/<file_name>'."
      )
    return folder_url, file_name

  @staticmethod
  def _find_file_in_dir(search_dir: str, file_name: str, downloaded_files: list[str] | None = None) -> str | None:
    if downloaded_files:
      for path in downloaded_files:
        if path and os.path.isfile(path) and os.path.basename(path) == file_name:
          return path

    for root, _, files in os.walk(search_dir):
      if file_name in files:
        return os.path.join(root, file_name)

    return None

  def download_template(self, output_path: str | None = None) -> str:
    """
    Splits GDRIVE_LINK_TO_TEMPLATE__ARTICLES into '<folder_url>/<file_name>',
    downloads the Google Drive folder into a temporary directory using gdown,
    and moves only the requested file to `output_path`.
    """
    template_url = self._get_template_url()
    folder_url, file_name = self._split_folder_and_filename(template_url)

    if output_path is None:
      dest_path = os.path.join(os.getcwd(), file_name)
    elif os.path.isdir(output_path):
      dest_path = os.path.join(output_path, file_name)
    else:
      dest_path = output_path

    parent_dir = os.path.dirname(dest_path)
    if parent_dir:
      os.makedirs(parent_dir, exist_ok=True)

    self._log_info(
      f"Downloading folder {folder_url} to extract '{file_name}' -> {dest_path} ..."
    )

    with tempfile.TemporaryDirectory() as tmp_dir:
      downloaded_files = gdown.download_folder(
        url=folder_url,
        output=tmp_dir,
      )
      if not downloaded_files:
        raise RuntimeError(
          f"Failed to download Google Drive folder '{folder_url}' from {self.TEMPLATE_ENV_VAR}."
        )

      source_file = self._find_file_in_dir(tmp_dir, file_name, downloaded_files)
      if not source_file:
        available = [os.path.basename(p) for p in downloaded_files if p]
        raise FileNotFoundError(
          f"File '{file_name}' not found in downloaded folder '{folder_url}'. "
          f"Downloaded files: {available}"
        )

      if file_name.lower().endswith(".xlsx") and not zipfile.is_zipfile(source_file):
        raise RuntimeError(
          f"Downloaded file '{file_name}' is not a valid .xlsx archive "
          "(Google Drive may have returned an HTML page)."
        )

      shutil.move(source_file, dest_path)

    self._log_info(f"Articles template downloaded to {dest_path}")
    return dest_path