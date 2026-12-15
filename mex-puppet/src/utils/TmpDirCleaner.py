"""TmpDirCleaner utility for safely emptying temporary directories under system TMP_DIR."""

from __future__ import annotations

import os
import shutil
import tempfile
from typing import Any


class TmpDirCleaner:
  """
  Safely empties a target temporary directory by removing all child files,
  symlinks, and subdirectories while preserving the target directory itself
  (important for Docker volume mount points such as `/tmp/mex-puppet`).

  Always verifies that the canonical target path is a strict child of the
  system temporary directory (`tempfile.gettempdir()`).
  """

  DEFAULT_SUBDIR = "mex-puppet"

  def __init__(self, logger=None, system_tmp_dir: str | None = None) -> None:
    self.logger = logger
    raw_tmp = system_tmp_dir if system_tmp_dir is not None else tempfile.gettempdir()
    self.system_tmp_dir = os.path.realpath(os.path.abspath(raw_tmp))

  def _log_info(self, message: str) -> None:
    if self.logger is not None:
      self.logger.info(message)

  def resolve_default_dir(self) -> str:
    env_dir = os.environ.get("MEX_PUPPET_TMP_DIR", "").strip()
    if env_dir:
      return env_dir
    return os.path.join(self.system_tmp_dir, self.DEFAULT_SUBDIR)

  def validate_target_dir(self, target_dir: str | None = None) -> str:
    """
    Validates that `target_dir` (or the default `/tmp/mex-puppet` dir when None)
    resolves to a strict child directory of `self.system_tmp_dir`.
    Raises `ValueError` otherwise.
    """
    raw = self.resolve_default_dir() if target_dir is None else target_dir
    if not isinstance(raw, str) or not raw.strip():
      raise ValueError("target_dir must be a non-empty path.")

    cleaned = raw.strip()
    if "\x00" in cleaned:
      raise ValueError("target_dir must not contain null bytes.")

    candidate = (
      cleaned if os.path.isabs(cleaned) else os.path.join(self.system_tmp_dir, cleaned)
    )
    target_real = os.path.realpath(os.path.abspath(candidate))

    try:
      common = os.path.commonpath([self.system_tmp_dir, target_real])
    except ValueError as exc:
      raise ValueError(
        f"target_dir '{raw}' must be a child of system TMP_DIR '{self.system_tmp_dir}'."
      ) from exc

    if common != self.system_tmp_dir or target_real == self.system_tmp_dir:
      raise ValueError(
        f"target_dir '{raw}' (resolved to '{target_real}') must be a strict "
        f"child directory of system TMP_DIR '{self.system_tmp_dir}'."
      )

    if os.path.exists(target_real) and not os.path.isdir(target_real):
      raise ValueError(f"target_dir points to an existing file: '{target_real}'.")

    return target_real

  @staticmethod
  def _dir_size_bytes(dir_path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(dir_path, followlinks=False):
      for fname in files:
        fpath = os.path.join(root, fname)
        try:
          if not os.path.islink(fpath):
            total += os.path.getsize(fpath)
        except OSError:
          pass
    return total

  def clean_tmp_dir(self, target_dir: str | None = None) -> dict[str, Any]:
    """
    Removes all child files, symlinks, and subdirectories inside `target_dir`
    (defaulting to `/tmp/mex-puppet`) while preserving the directory itself.
    Raises `ValueError` if `target_dir` is not a strict child of system TMP_DIR.
    """
    resolved_dir = self.validate_target_dir(target_dir)

    if not os.path.exists(resolved_dir):
      os.makedirs(resolved_dir, exist_ok=True)
      self._log_info(
        f"Created missing tmp directory '{resolved_dir}'; nothing to remove."
      )
      return {
        "tmp_dir": resolved_dir,
        "deleted_files": 0,
        "deleted_dirs": 0,
        "deleted_bytes": 0,
      }

    deleted_files = 0
    deleted_dirs = 0
    deleted_bytes = 0

    with os.scandir(resolved_dir) as entries:
      for entry in entries:
        if entry.is_symlink() or entry.is_file(follow_symlinks=False):
          if not entry.is_symlink():
            try:
              deleted_bytes += entry.stat(follow_symlinks=False).st_size
            except OSError:
              pass
          os.unlink(entry.path)
          deleted_files += 1
        elif entry.is_dir(follow_symlinks=False):
          deleted_bytes += self._dir_size_bytes(entry.path)
          shutil.rmtree(entry.path)
          deleted_dirs += 1

    size_mb = deleted_bytes / (1024 * 1024)
    self._log_info(
      f"Cleared tmp directory '{resolved_dir}': removed {deleted_files} file(s), "
      f"{deleted_dirs} dir(s) ({size_mb:.2f} MB)."
    )
    return {
      "tmp_dir": resolved_dir,
      "deleted_files": deleted_files,
      "deleted_dirs": deleted_dirs,
      "deleted_bytes": deleted_bytes,
    }
