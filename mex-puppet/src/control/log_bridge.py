"""Thread-safe Logger prompter bridge that buffers and broadcasts live logs over WebSocket."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from datetime import datetime, timezone
import threading

from control.models import LogEvent
from control.ws_hub import WebSocketHub


class WebSocketPrompter:
  """
  Drop-in replacement for `utils.Prompter` that prints logs to stdout,
  retains a bounded ring buffer for late-joining clients, and broadcasts
  each log entry over `WebSocketHub`.
  """

  def __init__(
    self,
    ws_hub: WebSocketHub,
    max_buffer: int = 500,
    current_job_id_fn: Callable[[], str | None] | None = None,
  ) -> None:
    self._ws_hub = ws_hub
    self._buffer: deque[LogEvent] = deque(maxlen=max_buffer)
    self._lock = threading.Lock()
    self._current_job_id_fn = current_job_id_fn

  def set_current_job_id_provider(self, fn: Callable[[], str | None]) -> None:
    self._current_job_id_fn = fn

  def emit(self, level: str, message: str) -> None:
    clean_level = str(level or "info").lower()
    text = str(message)
    job_id = self._current_job_id_fn() if self._current_job_id_fn else None
    event = LogEvent(
      ts=datetime.now(timezone.utc),
      level=clean_level,
      job_id=job_id,
      message=text,
    )

    prefix = f"[{clean_level.upper()}]"
    if job_id:
      prefix = f"{prefix}[{job_id[:8]}]"
    print(f"{prefix} {text}", flush=True)

    with self._lock:
      self._buffer.append(event)

    self._ws_hub.broadcast_threadsafe(
      {
        "type": "log",
        **event.model_dump(mode="json"),
      }
    )

  def print(self, text: str) -> None:
    self.emit("info", str(text))

  def prompt(self, text: str) -> str:
    self.emit("warn", f"Interactive prompt requested in server mode: {text}")
    raise RuntimeError("Interactive console prompt() is not supported in WebSocket server mode.")

  def recent_logs(self, limit: int = 200) -> list[LogEvent]:
    with self._lock:
      items = list(self._buffer)
    if limit > 0:
      return items[-limit:]
    return []
