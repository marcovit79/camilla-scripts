"""Pydantic schemas for mex-puppet WebSocket events, commands, queue, and REST API."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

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


class LogsResponse(BaseModel):
  logs: list[LogEvent]
