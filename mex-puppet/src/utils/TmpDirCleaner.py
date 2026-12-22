"""TmpDirCleaner utility for safely emptying the mex-puppet temporary directory."""

from __future__ import annotations

import os
import shutil
import tempfile
from typing import Any


class TmpDirCleaner:
  """
  Safely empties the mex-puppet temporary directory (or a subdirectory inside it)
  by removing all child files, symlinks, and subdirectories while preserving the
  target directory itself.

  The allowed root directory is resolved from:
  1. `base_tmp_dir` constructor argument, or
  2. `MEX_PUPPET_TMP_DIR` environment variable (e.g. `/app/files/tmp`), or
  3. `<system_tmp_dir>/mex-puppet` (strict child of `tempfile.gettempdir()`).

  Any explicit `target_dir` must resolve to `base_tmp_dir` itself or a child
  directory within it.
  """

  DEFAULT_SUBDIR = "mex-puppet"

  def __init__(
    self,
    logger=None,
    system_tmp_dir: str | None = None,
    base_tmp_dir: str | None = None,
  ) -> None:
    self.logger = logger
    raw_sys_tmp = system_tmp_dir if system_tmp_dir is not None else tempfile.gettempdir()
    self.system_tmp_dir = os.path.realpath(os.path.abspath(raw_sys_tmp))
    self._explicit_base_tmp_dir = base_tmp_dir

  def _log_info(self, message: str) -> None:
    if self.logger is not None:
      self.logger.info(message)

  def resolve_default_dir(self) -> str:
    if self._explicit_base_tmp_dir is not None and self._explicit_base_tmp_dir.strip():
      raw_base = self._explicit_base_tmp_dir.strip()
    else:
      env_dir = os.environ.get("MEX_PUPPET_TMP_DIR", "").strip()
      if env_dir:
        raw_base = env_dir
      else:
        raw_base = os.path.join(self.system_tmp_dir, self.DEFAULT_SUBDIR)

    if "\x00" in raw_base:
      raise ValueError("Temporary base directory must not contain null bytes.")

    resolved = os.path.realpath(os.path.abspath(raw_base))
    if resolved == os.path.dirname(resolved):
      raise ValueError(f"Refusing to use filesystem root '{resolved}' as tmp directory.")
    return resolved

  def validate_target_dir(self, target_dir: str | None = None) -> str:
    """
    Validates that `target_dir` (or the default tmp dir when None) resolves to
    the configured tmp root or a child directory inside it.
    Raises `ValueError` otherwise.
    """
    base_dir = self.resolve_default_dir()

    # When falling back to system_tmp_dir/mex-puppet (no explicit override),
    # keep enforcing that base_dir is a strict child of system_tmp_dir.
    if not self._explicit_base_tmp_dir and not os.environ.get("MEX_PUPPET_TMP_DIR", "").strip():
      common_sys = os.path.commonpath([self.system_tmp_dir, base_dir])
      if common_sys != self.system_tmp_dir or base_dir == self.system_tmp_dir:
        raise ValueError(
          f"Default tmp dir '{base_dir}' must be a strict child of system TMP_DIR '{self.system_tmp_dir}'."
        )

    if target_dir is None:
      target_real = base_dir
    else:
      if not isinstance(target_dir, str) or not target_dir.strip():
        raise ValueError("target_dir must be a non-empty path.")
      cleaned = target_dir.strip()
      if "\x00" in cleaned:
        raise ValueError("target_dir must not contain null bytes.")
      candidate = cleaned if os.path.isabs(cleaned) else os.path.join(base_dir, cleaned)
      target_real = os.path.realpath(os.path.abspath(candidate))

      try:
        common = os.path.commonpath([base_dir, target_real])
      except ValueError as exc:
        raise ValueError(
          f"target_dir '{target_dir}' must be within tmp directory '{base_dir}'."
        ) from exc

      if common != base_dir:
        raise ValueError(
          f"target_dir '{target_dir}' (resolved to '{target_real}') must be within "
          f"tmp directory '{base_dir}'."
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
    (defaulting to `MEX_PUPPET_TMP_DIR` or `/tmp/mex-puppet`) while preserving
    the directory itself.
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
