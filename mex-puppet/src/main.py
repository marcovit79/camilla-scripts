#!/usr/bin/env python3
"""FastAPI + Uvicorn WebSocket command server and queue/health REST API for mex-puppet."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime
import json
import os
import sys
import time
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from pydantic import ValidationError
import uvicorn

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
  sys.path.insert(0, SRC_DIR)

from control.commands import (
  CommandCategory,
  CommandRegistry,
  UnknownCommandError,
  build_default_registry,
)
from control.log_bridge import WebSocketPrompter
from control.models import (
  ClearHistoryResponse,
  ClearQueueResponse,
  CommandDefinition,
  CommandsResponse,
  HealthResponse,
  LogsResponse,
  QueuedJob,
  QueueSnapshot,
  ScriptEnqueueResponse,
  ScriptErrorResponse,
  ScriptRequest,
  ScriptValidateResponse,
)
from control.queue_manager import (
  CommandQueueManager,
  JobNotCancellableError,
  JobNotFoundError,
)
from control.reloader import is_develop_mode
from control.script_parser import ScriptParseError, ScriptParser
from control.ws_hub import WebSocketHub
from cron import (
  AddScheduleRequest,
  CronSchedulerService,
  DeleteScheduleResponse,
  DuplicateScheduleError,
  ScheduleEntry,
  ScheduleNotFoundError,
  ScheduleRepository,
  SchedulesResponse,
  ScheduleSyntaxError,
  ScriptFileNotFoundError,
  UpdateScheduleRequest,
  UpdateTimezoneRequest,
)
from utils.Logger import Logger


def _wait_for_x11_display(timeout_sec: float = 15.0) -> None:
  """Waits briefly for the local X11 Unix socket when DISPLAY=:N is configured."""
  display = os.environ.get("DISPLAY", "").strip()
  if not display.startswith(":"):
    return
  display_num = display[1:].split(".", 1)[0]
  if not display_num.isdigit():
    return
  socket_path = f"/tmp/.X11-unix/X{display_num}"
  deadline = time.monotonic() + timeout_sec
  while time.monotonic() < deadline:
    if os.path.exists(socket_path):
      return
    time.sleep(0.25)


def _default_puppet_factory(logger: Logger) -> Any:
  from MexalPupet import MexalPuppet

  base_download_dir = os.environ.get("DOWNLOAD_DIR", "").strip()
  if not base_download_dir:
    raise ValueError("Environment variable DOWNLOAD_DIR must be set.")

  _wait_for_x11_display()
  startup_date = datetime.now().strftime("%Y-%m-%d")
  return MexalPuppet(
    logger=logger,
    base_download_dir=base_download_dir,
    download_dir=startup_date,
    raise_on_error=True,
  )


def create_app(
  puppet_factory: Callable[[Logger], Any] | None = None,
  log_buffer_size: int = 500,
  history_size: int = 100,
  scripts_dir: str | None = None,
) -> FastAPI:
  ws_hub = WebSocketHub()
  prompter = WebSocketPrompter(ws_hub=ws_hub, max_buffer=log_buffer_size)
  logger = Logger(prompter)
  registry = build_default_registry()
  script_parser = ScriptParser(registry)
  factory = puppet_factory or _default_puppet_factory

  @asynccontextmanager
  async def lifespan(app: FastAPI):
    ws_hub.set_loop(asyncio.get_running_loop())
    started_monotonic = time.monotonic()

    logger.info("Starting mex-puppet WebSocket & REST control server ...")
    dev_reload = is_develop_mode()
    if dev_reload:
      logger.info(
        "DEVELOP mode enabled: MexalPupet, pages, and utils will be reloaded before each command."
      )
    puppet = factory(logger)
    queue_manager = CommandQueueManager(
      puppet=puppet,
      registry=registry,
      ws_hub=ws_hub,
      history_size=history_size,
      dev_reload=dev_reload,
    )
    prompter.set_current_job_id_provider(lambda: queue_manager.current_job_id)
    queue_manager.start()

    schedule_repo = ScheduleRepository(scripts_dir=scripts_dir)
    if not dev_reload:
      schedule_repo.seed_from_bundled_dir(logger=logger)
    cron_scheduler = CronSchedulerService(
      repository=schedule_repo,
      script_parser=script_parser,
      queue_manager=queue_manager,
      logger=logger,
    )
    cron_scheduler.start()

    app.state.ws_hub = ws_hub
    app.state.prompter = prompter
    app.state.logger = logger
    app.state.registry = registry
    app.state.script_parser = script_parser
    app.state.schedule_repo = schedule_repo
    app.state.cron_scheduler = cron_scheduler
    app.state.puppet = puppet
    app.state.queue_manager = queue_manager
    app.state.started_monotonic = started_monotonic

    logger.info(
      f"mex-puppet control server ready (download_dir='{puppet.download_dir}')."
    )
    try:
      yield
    finally:
      logger.info("Shutting down mex-puppet control server ...")
      cron_scheduler.stop()
      queue_manager.stop()
      close_fn = getattr(puppet, "close", None)
      if callable(close_fn):
        close_fn()

  app = FastAPI(
    title="mex-puppet Control API",
    description="Health and FIFO command queue REST API + WebSocket command/log channel.",
    lifespan=lifespan,
  )

  @app.get("/api/health", response_model=HealthResponse)
  def get_health() -> JSONResponse:
    qm: CommandQueueManager = app.state.queue_manager
    puppet = app.state.puppet
    hub: WebSocketHub = app.state.ws_hub
    snap = qm.snapshot()
    worker_alive = qm.is_worker_alive()
    browser_alive_fn = getattr(puppet, "is_browser_alive", None)
    browser_alive = bool(browser_alive_fn()) if callable(browser_alive_fn) else True
    healthy = worker_alive and browser_alive
    status_label = "ok" if healthy else "degraded"

    payload = HealthResponse(
      status=status_label,
      uptime_sec=round(time.monotonic() - app.state.started_monotonic, 2),
      worker_alive=worker_alive,
      browser_alive=browser_alive,
      running_job_id=snap.current.job_id if snap.current else None,
      pending_count=len(snap.pending),
      ws_clients=hub.client_count,
      base_download_dir=puppet.base_download_dir,
      download_dir=puppet.download_dir,
      download_subdir=puppet.get_download_subdir(),
      retry_attempts=qm.retryAttempts,
    )
    return JSONResponse(
      status_code=200 if worker_alive else 503,
      content=payload.model_dump(mode="json"),
    )

  @app.get("/api/queue", response_model=QueueSnapshot)
  def get_queue() -> QueueSnapshot:
    qm: CommandQueueManager = app.state.queue_manager
    return qm.snapshot()

  @app.get("/api/queue/{job_id}", response_model=QueuedJob)
  def get_queue_job(job_id: str) -> QueuedJob:
    qm: CommandQueueManager = app.state.queue_manager
    job = qm.get_job(job_id)
    if job is None:
      raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job

  @app.delete("/api/queue/history", response_model=ClearHistoryResponse)
  def clear_queue_history() -> ClearHistoryResponse:
    qm: CommandQueueManager = app.state.queue_manager
    cleared_count = qm.clear_history()
    return ClearHistoryResponse(cleared_count=cleared_count)

  @app.delete("/api/queue/{job_id}", response_model=QueuedJob)
  def cancel_queue_job(job_id: str) -> QueuedJob:
    qm: CommandQueueManager = app.state.queue_manager
    try:
      return qm.cancel(job_id)
    except JobNotFoundError as exc:
      raise HTTPException(status_code=404, detail=str(exc)) from exc
    except JobNotCancellableError as exc:
      raise HTTPException(status_code=409, detail=str(exc)) from exc

  @app.delete("/api/queue", response_model=ClearQueueResponse)
  def clear_queue() -> ClearQueueResponse:
    qm: CommandQueueManager = app.state.queue_manager
    cancelled_ids = qm.clear_pending()
    return ClearQueueResponse(
      cancelled_ids=cancelled_ids,
      cancelled_count=len(cancelled_ids),
    )

  @app.get("/api/logs", response_model=LogsResponse)
  def get_logs(limit: int = Query(default=200, ge=1, le=500)) -> LogsResponse:
    bridge: WebSocketPrompter = app.state.prompter
    return LogsResponse(logs=bridge.recent_logs(limit=limit))

  @app.get("/api/commands", response_model=CommandsResponse)
  def list_commands(
    category: CommandCategory | None = Query(
      default=None,
      description="Optional category ID filter.",
    ),
    include_advanced: bool = Query(
      default=True,
      description="When false, excludes commands marked as advanced.",
    ),
  ) -> CommandsResponse:
    reg: CommandRegistry = getattr(app.state, "registry", registry)
    return reg.list_command_definitions(
      category=category,
      include_advanced=include_advanced,
    )

  @app.get("/api/commands/{command_name}", response_model=CommandDefinition)
  def get_command(command_name: str) -> CommandDefinition:
    reg: CommandRegistry = getattr(app.state, "registry", registry)
    try:
      return reg.describe_command(command_name)
    except UnknownCommandError as exc:
      raise HTTPException(status_code=404, detail=str(exc)) from exc

  @app.post("/api/script/validate", response_model=ScriptValidateResponse)
  def validate_script(payload: ScriptRequest) -> ScriptValidateResponse:
    parser: ScriptParser = getattr(app.state, "script_parser", script_parser)
    return parser.validate(payload.script)

  @app.post(
    "/api/script/enqueue",
    response_model=ScriptEnqueueResponse,
    responses={422: {"model": ScriptErrorResponse}},
  )
  def enqueue_script(payload: ScriptRequest) -> JSONResponse:
    parser: ScriptParser = getattr(app.state, "script_parser", script_parser)
    qm: CommandQueueManager = app.state.queue_manager
    try:
      parsed = parser.parse(payload.script)
    except ScriptParseError as exc:
      err_payload = ScriptErrorResponse(errors=exc.errors)
      return JSONResponse(
        status_code=422,
        content=err_payload.model_dump(mode="json"),
      )

    enqueued = qm.enqueue_many([(item.cmd, item.params) for item in parsed])
    ok_payload = ScriptEnqueueResponse(enqueued_count=len(enqueued))
    return JSONResponse(
      status_code=200,
      content=ok_payload.model_dump(mode="json"),
    )

  @app.get("/api/schedules", response_model=SchedulesResponse)
  def list_schedules() -> SchedulesResponse:
    scheduler: CronSchedulerService = app.state.cron_scheduler
    return scheduler.list_schedules()

  @app.post("/api/schedules", status_code=201, response_model=ScheduleEntry)
  def add_schedule(
    payload: AddScheduleRequest,
    validate_script: bool = Query(
      default=True,
      description="Validate the referenced '*.cmds' file with ScriptParser before saving.",
    ),
  ) -> ScheduleEntry:
    scheduler: CronSchedulerService = app.state.cron_scheduler
    try:
      return scheduler.add_schedule(payload, validate_script=validate_script)
    except ScriptFileNotFoundError as exc:
      raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateScheduleError as exc:
      raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ScheduleSyntaxError as exc:
      raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ScriptParseError as exc:
      raise HTTPException(
        status_code=422,
        detail={
          "message": f"Script '{payload.file}' failed validation.",
          "errors": [err.model_dump(mode="json") for err in exc.errors],
        },
      ) from exc

  @app.put("/api/schedules/timezone", response_model=SchedulesResponse)
  def update_schedule_timezone(payload: UpdateTimezoneRequest) -> SchedulesResponse:
    scheduler: CronSchedulerService = app.state.cron_scheduler
    try:
      return scheduler.set_timezone(payload.timezone)
    except ScheduleSyntaxError as exc:
      raise HTTPException(status_code=422, detail=str(exc)) from exc

  @app.put("/api/schedules/{schedule_id}", response_model=ScheduleEntry)
  def replace_schedule(
    schedule_id: str,
    payload: AddScheduleRequest,
    validate_script: bool = Query(
      default=True,
      description="Validate the referenced '*.cmds' file with ScriptParser before saving.",
    ),
  ) -> ScheduleEntry:
    scheduler: CronSchedulerService = app.state.cron_scheduler
    try:
      return scheduler.update_schedule(
        schedule_id,
        payload,
        validate_script=validate_script,
      )
    except ScheduleNotFoundError as exc:
      raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ScriptFileNotFoundError as exc:
      raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateScheduleError as exc:
      raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ScheduleSyntaxError as exc:
      raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ScriptParseError as exc:
      raise HTTPException(
        status_code=422,
        detail={
          "message": f"Script '{payload.file}' failed validation.",
          "errors": [err.model_dump(mode="json") for err in exc.errors],
        },
      ) from exc

  @app.patch("/api/schedules/{schedule_id}", response_model=ScheduleEntry)
  def update_schedule(
    schedule_id: str,
    payload: UpdateScheduleRequest,
  ) -> ScheduleEntry:
    scheduler: CronSchedulerService = app.state.cron_scheduler
    try:
      return scheduler.set_active(schedule_id, payload.active)
    except ScheduleNotFoundError as exc:
      raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ScheduleSyntaxError as exc:
      raise HTTPException(status_code=422, detail=str(exc)) from exc

  @app.delete("/api/schedules/{schedule_id}", response_model=DeleteScheduleResponse)
  def delete_schedule(schedule_id: str) -> DeleteScheduleResponse:
    scheduler: CronSchedulerService = app.state.cron_scheduler
    try:
      deleted_id = scheduler.delete_schedule(schedule_id)
      return DeleteScheduleResponse(deleted_id=deleted_id)
    except ScheduleNotFoundError as exc:
      raise HTTPException(status_code=404, detail=str(exc)) from exc

  @app.post("/api/schedules/reload", response_model=SchedulesResponse)
  def reload_schedules() -> SchedulesResponse:
    scheduler: CronSchedulerService = app.state.cron_scheduler
    return scheduler.reload()

  @app.websocket("/ws")
  async def websocket_endpoint(ws: WebSocket) -> None:
    hub: WebSocketHub = app.state.ws_hub
    qm: CommandQueueManager = app.state.queue_manager
    bridge: WebSocketPrompter = app.state.prompter
    reg = app.state.registry

    await hub.connect(ws)
    try:
      snapshot_payload = {
        "type": "snapshot",
        "state": qm.get_state().model_dump(mode="json"),
        "queue": qm.snapshot().model_dump(mode="json"),
        "logs": [entry.model_dump(mode="json") for entry in bridge.recent_logs(limit=200)],
        "commands": reg.list_commands(),
      }
      await hub.send_personal(ws, snapshot_payload)

      while True:
        raw_text = await ws.receive_text()
        try:
          msg = json.loads(raw_text)
        except json.JSONDecodeError as exc:
          await hub.send_personal(
            ws,
            {
              "type": "error",
              "code": "BAD_JSON",
              "message": f"Invalid JSON payload: {exc}",
            },
          )
          continue

        if not isinstance(msg, dict):
          await hub.send_personal(
            ws,
            {
              "type": "error",
              "code": "BAD_REQUEST",
              "message": "WebSocket message must be a JSON object.",
            },
          )
          continue

        msg_type = msg.get("type")
        request_id = msg.get("request_id")

        if msg_type == "ping":
          await hub.send_personal(ws, {"type": "pong", "request_id": request_id})
          continue

        if msg_type != "command":
          await hub.send_personal(
            ws,
            {
              "type": "error",
              "request_id": request_id,
              "code": "UNSUPPORTED_MESSAGE_TYPE",
              "message": f"Unsupported message type: {msg_type!r}. Expected 'command' or 'ping'.",
            },
          )
          continue

        cmd_name = msg.get("cmd")
        params = msg.get("params") or {}
        if not isinstance(cmd_name, str) or not cmd_name.strip():
          await hub.send_personal(
            ws,
            {
              "type": "error",
              "request_id": request_id,
              "code": "VALIDATION_ERROR",
              "message": "Field 'cmd' must be a non-empty string.",
            },
          )
          continue

        try:
          job = qm.enqueue(cmd_name.strip(), params)
        except UnknownCommandError as exc:
          await hub.send_personal(
            ws,
            {
              "type": "error",
              "request_id": request_id,
              "code": "UNKNOWN_COMMAND",
              "message": str(exc),
            },
          )
          continue
        except (ValidationError, ValueError) as exc:
          await hub.send_personal(
            ws,
            {
              "type": "error",
              "request_id": request_id,
              "code": "VALIDATION_ERROR",
              "message": str(exc),
            },
          )
          continue

        await hub.send_personal(
          ws,
          {
            "type": "ack",
            "request_id": request_id,
            "job": job.model_dump(mode="json"),
          },
        )
    except WebSocketDisconnect:
      pass
    finally:
      hub.disconnect(ws)

  return app


app = create_app()


def main() -> None:
  host = os.environ.get("API_HOST", "0.0.0.0").strip() or "0.0.0.0"
  port = int(os.environ.get("API_PORT", "8000").strip() or "8000")
  uvicorn.run(
    app,
    host=host,
    port=port,
    workers=1,
    log_level="info",
  )


if __name__ == "__main__":
  main()
