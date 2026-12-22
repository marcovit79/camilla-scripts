"""APScheduler service managing scheduled `*.cmds` script execution."""

from __future__ import annotations

import datetime as dt
import threading
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from apscheduler.schedulers.background import BackgroundScheduler
from pydantic import ValidationError

from control.queue_manager import CommandQueueManager
from control.script_parser import ScriptParseError, ScriptParser
from cron.models import (
  AddScheduleRequest,
  ScheduleEntry,
  ScheduleItemConfig,
  SchedulesResponse,
  ScheduleType,
)
from cron.parser import (
  CompiledSchedule,
  DuplicateScheduleError,
  ScheduleNotFoundError,
  ScheduleSyntaxError,
  ScriptFileNotFoundError,
  compile_schedule_item,
)
from cron.repository import ScheduleRepository


class CronSchedulerService:
  """
  Loads `/app/files/scripts/schedule.yaml` into an in-memory APScheduler
  `BackgroundScheduler`, enqueuing `*.cmds` files through `ScriptParser` and
  `CommandQueueManager.enqueue_many(...)`.

  Behavior on downtime / missed runs:
  - Expired `at` entries stay untouched in `schedule.yaml` and are never executed.
  - Missed `cron` firings during downtime are never caught up (`MemoryJobStore`
    rebuilt fresh from `schedule.yaml` + `misfire_grace_time=5`, `coalesce=True`).
  """

  def __init__(
    self,
    repository: ScheduleRepository,
    script_parser: ScriptParser,
    queue_manager: CommandQueueManager,
    logger: Any = None,
  ) -> None:
    self._repo = repository
    self._script_parser = script_parser
    self._queue_manager = queue_manager
    self._logger = logger

    self._lock = threading.RLock()
    self._scheduler: BackgroundScheduler | None = None
    self._tz_name: str = repository.default_timezone
    self._tz: ZoneInfo = repository.resolve_timezone(repository.default_timezone)[1]
    self._entries: list[CompiledSchedule] = []
    self._load_errors: list[str] = []
    self._started = False

  def _log_info(self, message: str) -> None:
    if self._logger is not None:
      self._logger.info(f"[cron] {message}")

  def _log_warn(self, message: str) -> None:
    if self._logger is not None:
      self._logger.warn(f"[cron] {message}")

  def _log_error(self, message: str) -> None:
    if self._logger is not None:
      self._logger.error(f"[cron] {message}")

  def _now(self) -> dt.datetime:
    return dt.datetime.now(self._tz)

  def _create_scheduler(self, tz: ZoneInfo) -> BackgroundScheduler:
    return BackgroundScheduler(
      timezone=tz,
      job_defaults={
        "coalesce": True,
        "max_instances": 1,
        "misfire_grace_time": 5,
      },
    )

  def _register_job_unlocked(self, compiled: CompiledSchedule, now: dt.datetime) -> bool:
    """Registers an active, non-expired schedule in APScheduler. Returns True if scheduled."""
    if self._scheduler is None:
      return False
    if not compiled.item.active:
      return False
    if compiled.item.type == ScheduleType.AT:
      if compiled.run_at is None or compiled.run_at <= now:
        return False

    self._scheduler.add_job(
      func=self._on_trigger,
      trigger=compiled.trigger,
      args=[compiled.id, compiled.item.file],
      id=compiled.id,
      name=f"{compiled.item.type.value}:{compiled.item.file}",
      replace_existing=True,
    )
    return True

  def _remove_job_unlocked(self, schedule_id: str) -> None:
    if self._scheduler is None:
      return
    if self._scheduler.get_job(schedule_id) is not None:
      self._scheduler.remove_job(schedule_id)

  def _load_and_register_unlocked(self) -> None:
    self._entries = []
    self._load_errors = []

    try:
      raw_tz, raw_items = self._repo.load()
    except Exception as exc:
      self._load_errors.append(f"Failed to load schedule.yaml: {exc}")
      self._log_error(f"Failed to load schedule.yaml: {exc}")
      return

    self._tz_name, self._tz = self._repo.resolve_timezone(raw_tz)
    now = self._now()
    seen_ids: set[str] = set()
    scheduled_count = 0

    for idx, raw_item in enumerate(raw_items, start=1):
      try:
        if not isinstance(raw_item, dict):
          raise ScheduleSyntaxError(f"Entry #{idx} must be a YAML mapping.")
        cfg = ScheduleItemConfig.model_validate(raw_item)
        compiled = compile_schedule_item(cfg, self._tz)
      except (ValidationError, ScheduleSyntaxError) as exc:
        msg = f"Entry #{idx} skipped: {exc}"
        self._load_errors.append(msg)
        self._log_warn(msg)
        continue

      if compiled.id in seen_ids:
        msg = f"Entry #{idx} skipped: duplicate schedule id '{compiled.id}' ({compiled.item.file})."
        self._load_errors.append(msg)
        self._log_warn(msg)
        continue

      seen_ids.add(compiled.id)
      self._entries.append(compiled)

      if not compiled.item.active:
        self._log_info(
          f"Loaded inactive schedule '{compiled.id}' ({compiled.item.file}); not scheduled."
        )
        continue

      if compiled.item.type == ScheduleType.AT and compiled.run_at is not None and compiled.run_at <= now:
        self._log_info(
          f"Skipping past 'at' schedule '{compiled.id}' ({compiled.item.datetime} -> {compiled.item.file})."
        )
        continue

      if self._register_job_unlocked(compiled, now):
        scheduled_count += 1

    self._log_info(
      f"Loaded {len(self._entries)} schedule(s) ({scheduled_count} active) "
      f"from '{self._repo.config_path}' (tz={self._tz_name})."
    )

  def start(self) -> None:
    with self._lock:
      if self._started:
        return
      self._repo.ensure_scripts_dir()
      # Resolve initial timezone before instantiating BackgroundScheduler
      try:
        raw_tz, _ = self._repo.load()
      except Exception:
        raw_tz = self._repo.default_timezone
      self._tz_name, self._tz = self._repo.resolve_timezone(raw_tz)

      self._scheduler = self._create_scheduler(self._tz)
      self._load_and_register_unlocked()
      self._scheduler.start()
      self._started = True

  def stop(self) -> None:
    with self._lock:
      if not self._started:
        return
      if self._scheduler is not None:
        try:
          self._scheduler.shutdown(wait=False)
        except Exception:
          pass
        self._scheduler = None
      self._started = False

  def reload(self) -> SchedulesResponse:
    with self._lock:
      if self._scheduler is not None:
        self._scheduler.remove_all_jobs()
      else:
        self._scheduler = self._create_scheduler(self._tz)
      self._load_and_register_unlocked()
      return self.list_schedules()

  def _to_entry_unlocked(self, compiled: CompiledSchedule) -> ScheduleEntry:
    job = self._scheduler.get_job(compiled.id) if self._scheduler is not None else None
    next_run = getattr(job, "next_run_time", None) if job is not None else None
    return ScheduleEntry(
      id=compiled.id,
      type=compiled.item.type,
      datetime=compiled.item.datetime,
      cron_expr=compiled.item.cron_expr,
      file=compiled.item.file,
      active=compiled.item.active,
      scheduled=job is not None,
      next_run_time=next_run,
    )

  def list_schedules(self) -> SchedulesResponse:
    with self._lock:
      entries = [self._to_entry_unlocked(c) for c in self._entries]
      return SchedulesResponse(
        timezone=self._tz_name,
        config_path=self._repo.config_path,
        schedules=entries,
        available_scripts=self._repo.list_cmd_files(),
        load_errors=list(self._load_errors),
      )

  def add_schedule(
    self,
    request: AddScheduleRequest,
    validate_script: bool = True,
  ) -> ScheduleEntry:
    with self._lock:
      compiled = compile_schedule_item(request, self._tz)
      now = self._now()

      if compiled.item.type == ScheduleType.AT and compiled.item.active:
        if compiled.run_at is None or compiled.run_at <= now:
          raise ScheduleSyntaxError(
            f"Scheduled datetime '{compiled.item.datetime}' ({self._tz_name}) is in the past."
          )

      if any(existing.id == compiled.id for existing in self._entries):
        raise DuplicateScheduleError(
          f"Schedule already exists (id='{compiled.id}', file='{compiled.item.file}')."
        )

      if not self._repo.script_exists(compiled.item.file):
        raise ScriptFileNotFoundError(
          f"Script file '{compiled.item.file}' not found in '{self._repo.scripts_dir}'."
        )

      if validate_script:
        content = self._repo.read_script(compiled.item.file)
        # Raises ScriptParseError if script has any invalid lines
        self._script_parser.parse(content)

      updated_items = [c.item for c in self._entries] + [compiled.item]
      self._repo.save(self._tz_name, updated_items)
      self._entries.append(compiled)

      if compiled.item.active:
        self._register_job_unlocked(compiled, now)

      entry = self._to_entry_unlocked(compiled)
      self._log_info(
        f"Added schedule '{entry.id}' (type={entry.type.value}, file={entry.file}, "
        f"active={entry.active}, next_run={entry.next_run_time})."
      )
      return entry

  def set_active(self, schedule_id: str, active: bool) -> ScheduleEntry:
    with self._lock:
      idx = next((i for i, c in enumerate(self._entries) if c.id == schedule_id), None)
      if idx is None:
        raise ScheduleNotFoundError(f"Schedule '{schedule_id}' not found.")

      old = self._entries[idx]
      now = self._now()
      if active and old.item.type == ScheduleType.AT and old.run_at is not None and old.run_at <= now:
        raise ScheduleSyntaxError(
          f"Cannot activate expired 'at' schedule '{schedule_id}' ({old.item.datetime})."
        )

      updated_item = old.item.model_copy(update={"active": active})
      updated_compiled = CompiledSchedule(
        id=old.id,
        item=updated_item,
        trigger=old.trigger,
        run_at=old.run_at,
      )
      self._entries[idx] = updated_compiled
      self._repo.save(self._tz_name, [c.item for c in self._entries])

      if active:
        self._register_job_unlocked(updated_compiled, now)
      else:
        self._remove_job_unlocked(schedule_id)

      entry = self._to_entry_unlocked(updated_compiled)
      self._log_info(
        f"Updated schedule '{entry.id}' active={entry.active} (next_run={entry.next_run_time})."
      )
      return entry

  def update_schedule(
    self,
    schedule_id: str,
    request: AddScheduleRequest,
    validate_script: bool = True,
  ) -> ScheduleEntry:
    with self._lock:
      idx = next((i for i, c in enumerate(self._entries) if c.id == schedule_id), None)
      if idx is None:
        raise ScheduleNotFoundError(f"Schedule '{schedule_id}' not found.")

      compiled = compile_schedule_item(request, self._tz)
      now = self._now()

      if compiled.item.type == ScheduleType.AT and compiled.item.active:
        if compiled.run_at is None or compiled.run_at <= now:
          raise ScheduleSyntaxError(
            f"Scheduled datetime '{compiled.item.datetime}' ({self._tz_name}) is in the past."
          )

      if any(i != idx and existing.id == compiled.id for i, existing in enumerate(self._entries)):
        raise DuplicateScheduleError(
          f"Another schedule already exists with id='{compiled.id}' (file='{compiled.item.file}')."
        )

      if not self._repo.script_exists(compiled.item.file):
        raise ScriptFileNotFoundError(
          f"Script file '{compiled.item.file}' not found in '{self._repo.scripts_dir}'."
        )

      if validate_script:
        content = self._repo.read_script(compiled.item.file)
        self._script_parser.parse(content)

      old_id = self._entries[idx].id
      updated_entries = list(self._entries)
      updated_entries[idx] = compiled
      self._repo.save(self._tz_name, [c.item for c in updated_entries])
      self._entries = updated_entries

      self._remove_job_unlocked(old_id)
      if compiled.item.active:
        self._register_job_unlocked(compiled, now)

      entry = self._to_entry_unlocked(compiled)
      self._log_info(
        f"Edited schedule '{old_id}' -> '{entry.id}' (type={entry.type.value}, "
        f"file={entry.file}, active={entry.active}, next_run={entry.next_run_time})."
      )
      return entry

  def set_timezone(self, timezone_name: str) -> SchedulesResponse:
    cleaned = (timezone_name or "").strip()
    if not cleaned:
      raise ScheduleSyntaxError("Timezone must be a non-empty IANA timezone name (e.g. 'Europe/Rome').")
    try:
      new_tz = ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
      raise ScheduleSyntaxError(
        f"Invalid IANA timezone '{cleaned}' (examples: 'Europe/Rome', 'UTC', 'America/New_York')."
      ) from exc

    with self._lock:
      recompiled: list[CompiledSchedule] = []
      for existing in self._entries:
        recompiled.append(compile_schedule_item(existing.item, new_tz))

      self._repo.save(cleaned, [c.item for c in recompiled])
      self._tz_name = cleaned
      self._tz = new_tz
      self._entries = recompiled

      if self._scheduler is not None:
        self._scheduler.remove_all_jobs()
        now = self._now()
        for compiled in self._entries:
          self._register_job_unlocked(compiled, now)

      self._log_info(f"Updated scheduler timezone to '{self._tz_name}'.")
      return self.list_schedules()

  def delete_schedule(self, schedule_id: str) -> str:
    with self._lock:
      idx = next((i for i, c in enumerate(self._entries) if c.id == schedule_id), None)
      if idx is None:
        raise ScheduleNotFoundError(f"Schedule '{schedule_id}' not found.")

      removed = self._entries.pop(idx)
      self._remove_job_unlocked(schedule_id)
      self._repo.save(self._tz_name, [c.item for c in self._entries])
      self._log_info(f"Deleted schedule '{removed.id}' ({removed.item.file}).")
      return removed.id

  def _on_trigger(self, schedule_id: str, script_file: str) -> None:
    """Executed by APScheduler when a schedule fires: reads, parses, and enqueues."""
    try:
      content = self._repo.read_script(script_file)
      parsed = self._script_parser.parse(content)
      if not parsed:
        self._log_info(
          f"Triggered schedule '{schedule_id}' ({script_file}): 0 commands to enqueue."
        )
        return
      enqueued = self._queue_manager.enqueue_many([(item.cmd, item.params) for item in parsed])
      self._log_info(
        f"Triggered schedule '{schedule_id}' ({script_file}): "
        f"enqueued {len(enqueued)} command(s)."
      )
    except ScriptFileNotFoundError as exc:
      self._log_error(f"Schedule '{schedule_id}' failed: {exc}")
    except ScriptParseError as exc:
      self._log_error(
        f"Schedule '{schedule_id}' ({script_file}) validation failed: {exc}"
      )
    except Exception as exc:
      self._log_error(
        f"Schedule '{schedule_id}' ({script_file}) unexpected error: {exc}"
      )
