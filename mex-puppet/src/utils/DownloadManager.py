import os
import shutil
import time


class DownloadManager:

  def __init__(self, logger, driver=None, download_dir=None):
    self.logger = logger
    self.driver = driver
    self.download_dir = download_dir or os.path.expanduser("~/Downloads")
    os.makedirs(self.download_dir, exist_ok=True)

  def clean(self):
    """Deletes all files and folders inside the download directory."""
    if not os.path.exists(self.download_dir):
      os.makedirs(self.download_dir, exist_ok=True)
      return True

    self.logger.debug(f"Cleaning download directory: {self.download_dir}")
    for entry in os.listdir(self.download_dir):
      entry_path = os.path.join(self.download_dir, entry)
      try:
        if os.path.isfile(entry_path) or os.path.islink(entry_path):
          os.unlink(entry_path)
        elif os.path.isdir(entry_path):
          shutil.rmtree(entry_path)
      except Exception as e:
        self.logger.warn(f"Failed to delete {entry_path}: {e}")
        return False
    return True

  def _has_active_downloads(self):
    """Returns True if Firefox still has temporary .part files in the folder."""
    if not os.path.exists(self.download_dir):
      return False
    return any(
      name.endswith(".part")
      for name in os.listdir(self.download_dir)
    )

  def list_downloads(self, full_path=True):
    """Returns a sorted list of completed files in the download directory."""
    if not os.path.exists(self.download_dir):
      return []

    files = []
    for name in sorted(os.listdir(self.download_dir)):
      if name.startswith(".") or name.endswith(".part"):
        continue
      full = os.path.join(self.download_dir, name)
      if os.path.isfile(full):
        files.append(full if full_path else name)
    return files

  def wait_for_download(self, expected_files=1, timeout_sec=60, poll_interval=1.0):
    """
    Waits for downloads to start and finish (no .part files remaining and
    at least `expected_files` completed non-empty files present).
    Returns the list of downloaded files, or an empty list on timeout.
    """
    self.logger.debug(
      f"Waiting up to {timeout_sec}s for {expected_files} download(s) in {self.download_dir} ..."
    )
    start_time = time.time()

    while (time.time() - start_time) <= timeout_sec:
      active = self._has_active_downloads()
      completed = self.list_downloads(full_path=True)

      # Download is finished when no .part file exists and at least expected_files non-empty files are present
      if (
        not active
        and len(completed) >= expected_files
        and all(os.path.getsize(f) > 0 for f in completed)
      ):
        self.logger.debug(f"Download finished in {time.time() - start_time:.1f}s: {completed}")
        return completed

      time.sleep(poll_interval)

    self.logger.warn(
      f"Timeout ({timeout_sec}s) waiting for {expected_files} download(s) in {self.download_dir}"
    )
    return []

  def move_last_download(self, dest_path):
    """
    Moves the most recently modified downloaded file to dest_path.
    If dest_path is an existing directory, the file keeps its original filename inside it.
    Returns the final destination path, or None if no downloaded file exists.
    """
    completed = self.list_downloads(full_path=True)
    if not completed:
      self.logger.warn("No downloaded files found to move.")
      return None

    last_file = max(completed, key=os.path.getmtime)

    if os.path.isdir(dest_path):
      final_dest = os.path.join(dest_path, os.path.basename(last_file))
    else:
      parent_dir = os.path.dirname(dest_path)
      if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
      final_dest = dest_path

    self.logger.debug(f"Moving {last_file} -> {final_dest}")
    shutil.move(last_file, final_dest)
    return final_dest

  def mv_download_by_name(self, download_name, dest_path):
    """
    Looks for a file named `download_name` in the download directory and moves
    it to `dest_path` (which includes the destination filename).
    Returns `dest_path` on success, or None if the file does not exist.
    """
    src_path = os.path.join(self.download_dir, download_name)
    if not os.path.isfile(src_path):
      self.logger.warn(f"Downloaded file '{download_name}' not found in {self.download_dir}.")
      return None

    parent_dir = os.path.dirname(dest_path)
    if parent_dir:
      os.makedirs(parent_dir, exist_ok=True)

    self.logger.debug(f"Moving {src_path} -> {dest_path}")
    shutil.move(src_path, dest_path)
    return dest_path

  def close_downloads_panel(self, driver=None):
    """
    Closes the Firefox downloads popup panel by briefly switching to a new tab
    and back, which forces Firefox's UI to roll up open XUL popup panels.
    """
    drv = driver or self.driver
    if not drv:
      self.logger.warn("Cannot close downloads panel: no driver provided.")
      return False

    try:
      main_handle = drv.current_window_handle
      drv.switch_to.new_window("tab")
      drv.close()
      drv.switch_to.window(main_handle)
      return True
    except Exception as e:
      self.logger.warn(f"Failed to close downloads panel: {e}")
      return False


