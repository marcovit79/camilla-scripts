"""Validation and APScheduler trigger compilation for schedule entries."""

from __future__ import annotations

from dataclasses import dataclass
import datetime as dt
import hashlib
import os
from pathlib import PurePosixPath
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

from cron.models import ScheduleItemConfig, ScheduleType


class ScheduleError(ValueError):
  """Base error for invalid schedule configuration."""


class ScheduleSyntaxError(ScheduleError):
  """Raised when a schedule entry has invalid datetime, cron-expr, or filename."""


class DuplicateScheduleError(ScheduleError):
  """Raised when adding a schedule entry that already exists."""


class ScheduleNotFoundError(KeyError):
  """Raised when a schedule ID does not exist."""


class ScriptFileNotFoundError(FileNotFoundError):
  """Raised when a referenced `*.cmds` script file does not exist in scripts_dir."""


@dataclass(frozen=True)
class CompiledSchedule:
  """Validated schedule entry paired with its APScheduler trigger."""

  id: str
  item: ScheduleItemConfig
  trigger: DateTrigger | CronTrigger
  run_at: dt.datetime | None = None


def validate_script_filename(filename: str) -> str:
  """Validates that `filename` is a safe relative `*.cmds` path without traversal."""
  if not isinstance(filename, str) or not filename.strip():
    raise ScheduleSyntaxError("Field 'file' must be a non-empty '*.cmds' filename.")

  cleaned = filename.strip().replace("\\", "/")
  if "\x00" in cleaned:
    raise ScheduleSyntaxError("Field 'file' must not contain null bytes.")
  if cleaned.startswith("/") or os.path.isabs(cleaned):
    raise ScheduleSyntaxError("Field 'file' must be a relative path inside the scripts folder.")

  posix_path = PurePosixPath(cleaned)
  if any(part in ("..", "") for part in posix_path.parts):
    raise ScheduleSyntaxError("Field 'file' must not contain '..' path segments.")

  normalized = posix_path.as_posix()
  if not normalized.endswith(".cmds"):
    raise ScheduleSyntaxError("Field 'file' must have the '.cmds' extension.")

  return normalized


def compute_schedule_id(item: ScheduleItemConfig) -> str:
  """Computes a stable 12-char hex ID from the canonical schedule identity."""
  spec = item.datetime if item.type == ScheduleType.AT else item.cron_expr
  raw_key = f"{item.type.value}|{spec}|{item.file}"
  return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:12]


def compile_schedule_item(item: ScheduleItemConfig, tz: ZoneInfo) -> CompiledSchedule:
  """Validates fields and builds an APScheduler DateTrigger or CronTrigger."""
  clean_file = validate_script_filename(item.file)

  if item.type == ScheduleType.AT:
    raw_dt = (item.datetime or "").strip()
    try:
      parsed_naive = dt.datetime.strptime(raw_dt, "%Y-%m-%d %H:%M")
    except ValueError as exc:
      raise ScheduleSyntaxError(
        f"Invalid 'datetime' value '{raw_dt}'. Expected format: YYYY-MM-DD HH:mm."
      ) from exc

    run_at = parsed_naive.replace(tzinfo=tz)
    normalized_item = ScheduleItemConfig(
      type=ScheduleType.AT,
      datetime=run_at.strftime("%Y-%m-%d %H:%M"),
      file=clean_file,
      active=item.active,
    )
    trigger = DateTrigger(run_date=run_at, timezone=tz)
    return CompiledSchedule(
      id=compute_schedule_id(normalized_item),
      item=normalized_item,
      trigger=trigger,
      run_at=run_at,
    )

  if item.type == ScheduleType.CRON:
    raw_expr = " ".join((item.cron_expr or "").strip().split())
    parts = raw_expr.split(" ")
    if len(parts) != 5:
      raise ScheduleSyntaxError(
        f"Invalid 'cron-expr' value '{raw_expr}'. Expected a 5-field crontab expression "
        "(minute hour day month day_of_week)."
      )
    try:
      trigger = CronTrigger.from_crontab(raw_expr, timezone=tz)
    except ValueError as exc:
      raise ScheduleSyntaxError(f"Invalid 'cron-expr' value '{raw_expr}': {exc}") from exc

    normalized_item = ScheduleItemConfig(
      type=ScheduleType.CRON,
      cron_expr=raw_expr,
      file=clean_file,
      active=item.active,
    )
    return CompiledSchedule(
      id=compute_schedule_id(normalized_item),
      item=normalized_item,
      trigger=trigger,
      run_at=None,
    )

  raise ScheduleSyntaxError(f"Unsupported schedule type: {item.type!r}.")
