"""FIFO CommandQueueManager executing MexalPuppet commands on a single worker thread."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import threading
from typing import Any
import uuid

from pydantic import BaseModel

from control.commands import Command, CommandRegistry
from control.models import JobStatus, PuppetState, QueuedJob, QueueSnapshot
from control.reloader import is_develop_mode, reload_puppet_modules
from control.ws_hub import WebSocketHub


class JobNotFoundError(LookupError):
  """Raised when a requested job_id does not exist."""


class JobNotCancellableError(RuntimeError):
  """Raised when attempting to cancel a job that is already running or finished."""


@dataclass
class _QueueItem:
  job: QueuedJob
  command: Command
  validated_params: BaseModel


class CommandQueueManager:
  """
  Thread-safe FIFO command queue that executes MexalPuppet commands sequentially
  on a single dedicated worker thread and broadcasts job/queue updates over WebSocket.
  """

  def __init__(
    self,
    puppet: Any,
    registry: CommandRegistry,
    ws_hub: WebSocketHub,
    history_size: int = 100,
    retry_attempts: int = 1,
    retry_delay_sec: float = 1.0,
    dev_reload: bool | None = None,
  ) -> None:
    self._puppet = puppet
    self._registry = registry
    self._ws_hub = ws_hub
    self._lock = threading.Lock()
    self._cond = threading.Condition(self._lock)
    self._pending: deque[_QueueItem] = deque()
    self._current: _QueueItem | None = None
    self._history: deque[QueuedJob] = deque(maxlen=history_size)
    self._last_executed_job: QueuedJob | None = None
    self._stop_requested = False
    self._worker: threading.Thread | None = None
    self._retry_attempts = 1
    self._retry_delay_sec = max(0.0, float(retry_delay_sec))
    self._dev_reload = is_develop_mode() if dev_reload is None else bool(dev_reload)
    self.retryAttempts = retry_attempts

  @property
  def dev_reload(self) -> bool:
    return self._dev_reload

  @property
  def retryAttempts(self) -> int:
    with self._lock:
      return self._retry_attempts

  @retryAttempts.setter
  def retryAttempts(self, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
      raise ValueError("retryAttempts must be a positive integer (>= 1).")
    with self._lock:
      self._retry_attempts = value

  def start(self) -> None:
    with self._lock:
      if self._worker is not None and self._worker.is_alive():
        return
      self._stop_requested = False
      self._worker = threading.Thread(
        target=self._worker_loop,
        name="mex-puppet-worker",
        daemon=True,
      )
      self._worker.start()

  def stop(self, timeout: float = 5.0) -> None:
    with self._cond:
      self._stop_requested = True
      self._cond.notify_all()
      worker = self._worker
    if worker is not None:
      worker.join(timeout=timeout)

  def is_worker_alive(self) -> bool:
    with self._lock:
      return bool(self._worker is not None and self._worker.is_alive())

  @property
  def current_job_id(self) -> str | None:
    with self._lock:
      return self._current.job.job_id if self._current is not None else None

  def get_last_executed_job(self) -> QueuedJob | None:
    with self._lock:
      if self._last_executed_job is None:
        return None
      return self._last_executed_job.model_copy(deep=True)

  def pending_count(self) -> int:
    with self._lock:
      return len(self._pending)

  def get_state(self) -> PuppetState:
    return PuppetState(
      base_download_dir=self._puppet.base_download_dir,
      download_dir=self._puppet.download_dir,
      download_subdir=self._puppet.get_download_subdir(),
      retry_attempts=self.retryAttempts,
    )

  def _snapshot_unlocked(self) -> QueueSnapshot:
    return QueueSnapshot(
      current=self._current.job.model_copy(deep=True) if self._current else None,
      pending=[item.job.model_copy(deep=True) for item in self._pending],
      history=[job.model_copy(deep=True) for job in reversed(self._history)],
    )

  def snapshot(self) -> QueueSnapshot:
    with self._lock:
      return self._snapshot_unlocked()

  def _broadcast_queue_update(self, snap: QueueSnapshot) -> None:
    self._ws_hub.broadcast_threadsafe(
      {
        "type": "queue_updated",
        **snap.model_dump(mode="json"),
      }
    )

  def _broadcast_job_event(self, event_name: str, job: QueuedJob) -> None:
    self._ws_hub.broadcast_threadsafe(
      {
        "type": "job_event",
        "event": event_name,
        "job": job.model_dump(mode="json"),
      }
    )

  def _broadcast_state_update(self) -> None:
    state = self.get_state()
    self._ws_hub.broadcast_threadsafe(
      {
        "type": "state_updated",
        **state.model_dump(mode="json"),
      }
    )

  def enqueue(
    self,
    cmd_name: str,
    raw_params: dict[str, Any] | None = None,
  ) -> QueuedJob:
    command, validated_params = self._registry.validate(cmd_name, raw_params)

    job = QueuedJob(
      job_id=uuid.uuid4().hex[:12],
      cmd=command.name,
      params=validated_params.model_dump(mode="json"),
      status=JobStatus.QUEUED,
      created_at=datetime.now(timezone.utc),
    )
    item = _QueueItem(job=job, command=command, validated_params=validated_params)

    with self._cond:
      self._pending.append(item)
      job_copy = job.model_copy(deep=True)
      snap = self._snapshot_unlocked()
      self._cond.notify()

    self._broadcast_job_event("queued", job_copy)
    self._broadcast_queue_update(snap)
    return job_copy

  def enqueue_many(
    self,
    commands: list[tuple[str, dict[str, Any] | None]],
  ) -> list[QueuedJob]:
    """
    Validates and atomically enqueues multiple commands under a single lock,
    broadcasting a single `queue_updated` event without modifying the event model.
    """
    if not commands:
      return []

    now = datetime.now(timezone.utc)
    items: list[_QueueItem] = []
    job_copies: list[QueuedJob] = []
    for cmd_name, raw_params in commands:
      command, validated_params = self._registry.validate(cmd_name, raw_params)
      job = QueuedJob(
        job_id=uuid.uuid4().hex[:12],
        cmd=command.name,
        params=validated_params.model_dump(mode="json"),
        status=JobStatus.QUEUED,
        created_at=now,
      )
      items.append(_QueueItem(job=job, command=command, validated_params=validated_params))
      job_copies.append(job.model_copy(deep=True))

    with self._cond:
      self._pending.extend(items)
      snap = self._snapshot_unlocked()
      self._cond.notify()

    self._broadcast_queue_update(snap)
    return job_copies

  def get_job(self, job_id: str) -> QueuedJob | None:
    with self._lock:
      if self._current is not None and self._current.job.job_id == job_id:
        return self._current.job.model_copy(deep=True)
      for item in self._pending:
        if item.job.job_id == job_id:
          return item.job.model_copy(deep=True)
      for job in self._history:
        if job.job_id == job_id:
          return job.model_copy(deep=True)
    return None

  def cancel(self, job_id: str) -> QueuedJob:
    with self._lock:
      if self._current is not None and self._current.job.job_id == job_id:
        raise JobNotCancellableError(
          f"Job '{job_id}' is currently running and cannot be cancelled."
        )

      for idx, item in enumerate(self._pending):
        if item.job.job_id == job_id:
          del self._pending[idx]
          item.job.status = JobStatus.CANCELLED
          item.job.finished_at = datetime.now(timezone.utc)
          self._history.append(item.job)
          job_copy = item.job.model_copy(deep=True)
          snap = self._snapshot_unlocked()
          break
      else:
        for job in self._history:
          if job.job_id == job_id:
            raise JobNotCancellableError(
              f"Job '{job_id}' already finished with status '{job.status.value}'."
            )
        raise JobNotFoundError(f"Job '{job_id}' not found.")

    self._broadcast_job_event("cancelled", job_copy)
    self._broadcast_queue_update(snap)
    return job_copy

  def clear_pending_count(self, count: int = 0) -> tuple[list[str], int]:
    """
    Removes pending jobs from the front (head) of the FIFO queue:
    - count == 0: remove all pending jobs
    - count > 0: remove up to `count` jobs from the front
    - count < 0: remove from the front so `abs(count)` trailing jobs remain
    Returns `(cancelled_job_ids, remaining_pending_count)`.
    """
    cancelled_jobs: list[QueuedJob] = []
    snap: QueueSnapshot | None = None
    with self._lock:
      pending_len = len(self._pending)
      if count == 0:
        to_remove = pending_len
      elif count > 0:
        to_remove = min(count, pending_len)
      else:
        to_remove = max(0, pending_len - abs(count))

      if to_remove > 0:
        now = datetime.now(timezone.utc)
        for _ in range(to_remove):
          item = self._pending.popleft()
          item.job.status = JobStatus.CANCELLED
          item.job.finished_at = now
          self._history.append(item.job)
          cancelled_jobs.append(item.job.model_copy(deep=True))
        snap = self._snapshot_unlocked()
      remaining = len(self._pending)

    if snap is not None:
      for job_copy in cancelled_jobs:
        self._broadcast_job_event("cancelled", job_copy)
      self._broadcast_queue_update(snap)
    return [job.job_id for job in cancelled_jobs], remaining

  def clear_pending(self) -> list[str]:
    cancelled_ids, _ = self.clear_pending_count(0)
    return cancelled_ids

  def clear_history(self) -> int:
    snap: QueueSnapshot | None = None
    with self._lock:
      cleared_count = len(self._history)
      if cleared_count > 0:
        self._history.clear()
        snap = self._snapshot_unlocked()

    if snap is not None:
      self._broadcast_queue_update(snap)
    return cleared_count

  def _worker_loop(self) -> None:
    while True:
      with self._cond:
        while not self._pending and not self._stop_requested:
          self._cond.wait()
        if self._stop_requested:
          return
        item = self._pending.popleft()
        max_attempts = self._retry_attempts if item.command.retryable else 1
        item.job.status = JobStatus.RUNNING
        item.job.started_at = datetime.now(timezone.utc)
        item.job.max_attempts = max_attempts
        item.job.attempts = 0
        self._current = item
        started_copy = item.job.model_copy(deep=True)
        start_snap = self._snapshot_unlocked()

      self._broadcast_job_event("started", started_copy)
      self._broadcast_queue_update(start_snap)

      error_msg: str | None = None
      result_data: dict[str, Any] | None = None
      logger = getattr(self._puppet, "logger", None)

      if self._dev_reload and not item.command.skip_dev_reload:
        try:
          reloaded = reload_puppet_modules(self._puppet)
          if logger is not None:
            logger.info(
              f"[DEVELOP] Reloaded {len(reloaded)} module(s) before '{item.job.cmd}'."
            )
        except Exception as exc:
          error_msg = f"Hot-reload failed before '{item.job.cmd}': {exc}"
          if logger is not None:
            logger.error(error_msg)

      if error_msg is None:
        for attempt in range(1, max_attempts + 1):
          with self._lock:
            if self._stop_requested:
              break
            item.job.attempts = attempt
            attempt_snap = self._snapshot_unlocked()
          self._broadcast_queue_update(attempt_snap)

          if max_attempts > 1 and logger is not None:
            logger.info(
              f"Executing command '{item.job.cmd}' (attempt {attempt}/{max_attempts}) ..."
            )

          try:
            result_data = item.command.run(
              self._puppet,
              item.validated_params,
              queue_manager=self,
            )
            error_msg = None
            break
          except Exception as exc:
            error_msg = str(exc)
            if attempt < max_attempts:
              if logger is not None:
                logger.warn(
                  f"Command '{item.job.cmd}' failed on attempt {attempt}/{max_attempts}: "
                  f"{error_msg}. Retrying ..."
                )
              if self._retry_delay_sec > 0:
                with self._cond:
                  self._cond.wait(timeout=self._retry_delay_sec)
                  if self._stop_requested:
                    break
            else:
              if max_attempts > 1 and logger is not None:
                logger.error(
                  f"Command '{item.job.cmd}' failed after {max_attempts} attempt(s): {error_msg}"
                )

      with self._lock:
        item.job.finished_at = datetime.now(timezone.utc)
        if error_msg is None:
          item.job.status = JobStatus.COMPLETED
          item.job.result = result_data
          event_name = "completed"
        else:
          item.job.status = JobStatus.FAILED
          item.job.error = error_msg
          event_name = "failed"
        self._history.append(item.job)
        self._last_executed_job = item.job.model_copy(deep=True)
        self._current = None
        finished_copy = item.job.model_copy(deep=True)
        finish_snap = self._snapshot_unlocked()

      self._broadcast_job_event(event_name, finished_copy)
      self._broadcast_queue_update(finish_snap)
      if error_msg is None and (
        item.command.mutates_download_dir or item.command.mutates_state
      ):
        self._broadcast_state_update()
