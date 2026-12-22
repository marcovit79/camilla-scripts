"""Thread-safe YAML repository for `/app/files/scripts/schedule.yaml` and `*.cmds` files."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from cron.models import ScheduleItemConfig
from cron.parser import (
  ScheduleSyntaxError,
  ScriptFileNotFoundError,
  validate_script_filename,
)


DEFAULT_SCRIPTS_DIR = "/app/files/scripts"
DEFAULT_BUNDLED_SCRIPTS_DIR = "/app/scripts"
DEFAULT_TIMEZONE = "Europe/Rome"
SCHEDULE_FILENAME = "schedule.yaml"


class ScheduleRepository:
  """Manages persistence of `schedule.yaml` and reading of `*.cmds` files."""

  def __init__(
    self,
    scripts_dir: str | None = None,
    default_timezone: str | None = None,
  ) -> None:
    raw_dir = (
      scripts_dir
      if scripts_dir is not None
      else os.environ.get("SCRIPTS_DIR", DEFAULT_SCRIPTS_DIR)
    ).strip() or DEFAULT_SCRIPTS_DIR
    self._scripts_dir = os.path.realpath(os.path.abspath(raw_dir))
    self._default_timezone = (
      default_timezone
      if default_timezone is not None
      else os.environ.get("TZ", DEFAULT_TIMEZONE)
    ).strip() or DEFAULT_TIMEZONE
    self._lock = threading.RLock()

  @property
  def scripts_dir(self) -> str:
    return self._scripts_dir

  @property
  def config_path(self) -> str:
    return os.path.join(self._scripts_dir, SCHEDULE_FILENAME)

  @property
  def default_timezone(self) -> str:
    return self._default_timezone

  def ensure_scripts_dir(self) -> None:
    os.makedirs(self._scripts_dir, exist_ok=True)

  def seed_from_bundled_dir(
    self,
    bundled_dir: str | None = None,
    logger: Any = None,
  ) -> dict[str, list[str]]:
    """
    Seeds bundled files from `/app/scripts` into `scripts_dir` (`/app/files/scripts`):
    - `*.cmds` / `*.cmd` files: always copied, overriding existing files so updated
      bundled scripts from a rebuilt image take effect immediately.
    - Other non-hidden files (e.g. default `schedule.yaml`): copied only if missing.
    - Hidden dotfiles (e.g. `.gitkeep`) are skipped.
    """
    raw_bundled = (
      bundled_dir
      if bundled_dir is not None
      else os.environ.get("BUNDLED_SCRIPTS_DIR", DEFAULT_BUNDLED_SCRIPTS_DIR)
    ).strip() or DEFAULT_BUNDLED_SCRIPTS_DIR
    src_root = os.path.realpath(os.path.abspath(raw_bundled))

    overwritten: list[str] = []
    created: list[str] = []

    with self._lock:
      self.ensure_scripts_dir()
      if not os.path.isdir(src_root) or src_root == self._scripts_dir:
        return {"created": created, "overwritten": overwritten}

      for root, dirs, files in os.walk(src_root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for fname in sorted(files):
          if fname.startswith("."):
            continue
          src_file = os.path.join(root, fname)
          rel_path = os.path.relpath(src_file, src_root)
          dst_file = os.path.join(self._scripts_dir, rel_path)
          dst_real = os.path.realpath(os.path.abspath(dst_file))
          if os.path.commonpath([self._scripts_dir, dst_real]) != self._scripts_dir:
            continue

          os.makedirs(os.path.dirname(dst_file), exist_ok=True)
          is_cmd_file = fname.endswith(".cmds") or fname.endswith(".cmd")
          existed = os.path.exists(dst_file)

          if is_cmd_file:
            shutil.copy2(src_file, dst_file)
            rel_posix = rel_path.replace(os.sep, "/")
            if existed:
              overwritten.append(rel_posix)
            else:
              created.append(rel_posix)
          elif not existed:
            shutil.copy2(src_file, dst_file)
            created.append(rel_path.replace(os.sep, "/"))

    if logger is not None and (created or overwritten):
      logger.info(
        f"[cron] Seeded scripts from '{src_root}' into '{self._scripts_dir}' "
        f"(created={len(created)}, overwritten={len(overwritten)})."
      )
    return {"created": created, "overwritten": overwritten}

  def resolve_timezone(self, tz_name: str | None) -> tuple[str, ZoneInfo]:
    candidate = (tz_name or "").strip() or self._default_timezone
    try:
      return candidate, ZoneInfo(candidate)
    except ZoneInfoNotFoundError:
      return "UTC", ZoneInfo("UTC")

  def load(self) -> tuple[str, list[Any]]:
    """
    Loads `(timezone, raw_schedule_items)` from `schedule.yaml`.
    Accepts either `{timezone: ..., schedules: [...]}` or a bare YAML list `[...]`.
    Returns `(default_timezone, [])` if `schedule.yaml` does not exist or is empty.
    """
    with self._lock:
      self.ensure_scripts_dir()
      path = self.config_path
      if not os.path.exists(path):
        return self._default_timezone, []

      with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)

      if data is None:
        return self._default_timezone, []

      if isinstance(data, list):
        return self._default_timezone, data

      if isinstance(data, dict):
        tz_raw = data.get("timezone")
        tz_name = str(tz_raw).strip() if isinstance(tz_raw, str) and tz_raw.strip() else self._default_timezone
        schedules = data.get("schedules")
        if schedules is None:
          return tz_name, []
        if not isinstance(schedules, list):
          raise ScheduleSyntaxError("Field 'schedules' in schedule.yaml must be a YAML list.")
        return tz_name, schedules

      raise ScheduleSyntaxError(
        "schedule.yaml must contain a mapping with 'schedules' or a top-level YAML list."
      )

  def save(self, timezone: str, items: list[ScheduleItemConfig]) -> None:
    """Atomically writes `schedule.yaml` to disk."""
    with self._lock:
      self.ensure_scripts_dir()
      serialized_items = [
        item.model_dump(mode="json", by_alias=True, exclude_none=True)
        for item in items
      ]
      payload = {
        "timezone": timezone,
        "schedules": serialized_items,
      }
      yaml_text = yaml.safe_dump(
        payload,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
      )

      tmp_path: str | None = None
      try:
        with tempfile.NamedTemporaryFile(
          mode="w",
          encoding="utf-8",
          dir=self._scripts_dir,
          prefix=".schedule.",
          suffix=".yaml.tmp",
          delete=False,
        ) as tmp_fh:
          tmp_fh.write(yaml_text)
          tmp_fh.flush()
          os.fsync(tmp_fh.fileno())
          tmp_path = tmp_fh.name
        os.replace(tmp_path, self.config_path)
        tmp_path = None
      finally:
        if tmp_path and os.path.exists(tmp_path):
          try:
            os.unlink(tmp_path)
          except OSError:
            pass

  def resolve_script_path(self, filename: str) -> str:
    """Validates and resolves `<filename>.cmds` strictly inside `scripts_dir`."""
    clean_name = validate_script_filename(filename)
    candidate = os.path.join(self._scripts_dir, clean_name)
    resolved = os.path.realpath(os.path.abspath(candidate))
    if os.path.commonpath([self._scripts_dir, resolved]) != self._scripts_dir:
      raise ScheduleSyntaxError(
        f"Script path '{filename}' escapes scripts directory '{self._scripts_dir}'."
      )
    return resolved

  def script_exists(self, filename: str) -> bool:
    path = self.resolve_script_path(filename)
    return os.path.isfile(path)

  def read_script(self, filename: str) -> str:
    path = self.resolve_script_path(filename)
    if not os.path.isfile(path):
      raise ScriptFileNotFoundError(
        f"Script file '{filename}' not found in '{self._scripts_dir}'."
      )
    with open(path, "r", encoding="utf-8") as fh:
      return fh.read()

  def list_cmd_files(self) -> list[str]:
    """Lists all `*.cmds` files inside `scripts_dir` as POSIX relative paths."""
    with self._lock:
      self.ensure_scripts_dir()
      found: list[str] = []
      for root, dirs, files in os.walk(self._scripts_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for fname in sorted(files):
          if fname.endswith(".cmds") and not fname.startswith("."):
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, self._scripts_dir).replace(os.sep, "/")
            found.append(rel)
      return sorted(found)
