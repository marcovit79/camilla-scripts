"""WebSocket connection hub for broadcasting live logs and queue/state events."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import WebSocket


class WebSocketHub:
  """Tracks connected WebSocket clients and broadcasts JSON events safely."""

  def __init__(self) -> None:
    self._clients: set[WebSocket] = set()
    self._loop: asyncio.AbstractEventLoop | None = None

  def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
    self._loop = loop

  async def connect(self, ws: WebSocket) -> None:
    await ws.accept()
    self._clients.add(ws)

  def disconnect(self, ws: WebSocket) -> None:
    self._clients.discard(ws)

  @property
  def client_count(self) -> int:
    return len(self._clients)

  async def send_personal(self, ws: WebSocket, payload: dict[str, Any]) -> None:
    try:
      await ws.send_json(payload)
    except Exception:
      self.disconnect(ws)

  async def broadcast(self, payload: dict[str, Any]) -> None:
    if not self._clients:
      return
    dead: list[WebSocket] = []
    for ws in list(self._clients):
      try:
        await ws.send_json(payload)
      except Exception:
        dead.append(ws)
    for ws in dead:
      self.disconnect(ws)

  def broadcast_threadsafe(self, payload: dict[str, Any]) -> None:
    """Schedules a broadcast from a non-asyncio worker thread."""
    loop = self._loop
    if loop is None or loop.is_closed():
      return
    try:
      asyncio.run_coroutine_threadsafe(self.broadcast(payload), loop)
    except RuntimeError:
      pass
