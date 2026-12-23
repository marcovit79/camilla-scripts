"""Pydantic schemas for mex-puppet WebSocket events, commands, queue, and REST API."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class JobStatus(str, Enum):
  QUEUED = "queued"
  RUNNING = "running"
  COMPLETED = "completed"
  FAILED = "failed"
  CANCELLED = "cancelled"


class QueuedJob(BaseModel):
  job_id: str
  cmd: str
  params: dict[str, Any] = Field(default_factory=dict)
  status: JobStatus = JobStatus.QUEUED
  attempts: int = 0
  max_attempts: int = 1
  created_at: datetime
  started_at: datetime | None = None
  finished_at: datetime | None = None
  result: dict[str, Any] | None = None
  error: str | None = None


class QueueSnapshot(BaseModel):
  current: QueuedJob | None = None
  pending: list[QueuedJob] = Field(default_factory=list)
  history: list[QueuedJob] = Field(default_factory=list)


class PuppetState(BaseModel):
  base_download_dir: str
  download_dir: str
  download_subdir: str
  retry_attempts: int = 1


class LogEvent(BaseModel):
  ts: datetime
  level: str
  job_id: str | None = None
  message: str


class HealthResponse(BaseModel):
  status: str
  uptime_sec: float
  worker_alive: bool
  browser_alive: bool
  running_job_id: str | None = None
  pending_count: int
  ws_clients: int
  base_download_dir: str
  download_dir: str
  download_subdir: str
  retry_attempts: int = 1


class ClearQueueResponse(BaseModel):
  cancelled_ids: list[str]
  cancelled_count: int


class ClearHistoryResponse(BaseModel):
  cleared_count: int


class LogsResponse(BaseModel):
  logs: list[LogEvent]


class ParamConstraints(BaseModel):
  min: int | float | None = None
  max: int | float | None = None
  min_length: int | None = None
  max_length: int | None = None
  pattern: str | None = None


class CommandParamDefinition(BaseModel):
  name: str
  label: str
  description: str
  type: Literal["string", "integer", "number", "boolean"]
  format: str | None = None
  required: bool
  nullable: bool
  default: Any = None
  placeholder: str | None = None
  constraints: ParamConstraints = Field(default_factory=ParamConstraints)


class CommandCategoryDefinition(BaseModel):
  id: str
  label: str
  description: str
  order: int


class CommandDefinition(BaseModel):
  name: str
  label: str
  description: str
  category: str
  order: int
  advanced: bool = False
  ui_variant: str = "secondary"
  retryable: bool = True
  mutates_state: bool = False
  mutates_download_dir: bool = False
  params: list[CommandParamDefinition] = Field(default_factory=list)
  params_schema: dict[str, Any] = Field(default_factory=dict)


class CommandsResponse(BaseModel):
  categories: list[CommandCategoryDefinition] = Field(default_factory=list)
  commands: list[CommandDefinition] = Field(default_factory=list)


class ScriptRequest(BaseModel):
  script: str = ""


class ScriptLineError(BaseModel):
  line: int
  column: int | None = None
  raw_line: str
  code: str
  message: str


class ParsedScriptCommand(BaseModel):
  line: int
  cmd: str
  params: dict[str, Any] = Field(default_factory=dict)


class ScriptValidateResponse(BaseModel):
  valid: bool
  command_count: int
  resolved_variables: dict[str, str] = Field(default_factory=dict)
  errors: list[ScriptLineError] = Field(default_factory=list)


class ScriptEnqueueResponse(BaseModel):
  enqueued_count: int


class ScriptErrorResponse(BaseModel):
  errors: list[ScriptLineError] = Field(default_factory=list)
