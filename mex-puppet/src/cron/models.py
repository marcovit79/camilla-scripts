"""Pydantic schemas for scheduled script execution and REST API."""

from __future__ import annotations

import datetime as dt
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ScheduleType(str, Enum):
  AT = "at"
  CRON = "cron"


class ScheduleItemConfig(BaseModel):
  """Single schedule entry persisted in `/app/files/scripts/schedule.yaml`."""

  model_config = ConfigDict(populate_by_name=True, extra="forbid")

  type: ScheduleType
  datetime: str | None = None
  cron_expr: str | None = Field(default=None, alias="cron-expr")
  file: str
  active: bool = True

  @model_validator(mode="after")
  def validate_type_fields(self) -> ScheduleItemConfig:
    if self.type == ScheduleType.AT:
      if not self.datetime or not self.datetime.strip():
        raise ValueError("Field 'datetime' is required when type is 'at'.")
      if self.cron_expr is not None:
        raise ValueError("Field 'cron-expr' is not allowed when type is 'at'.")
      self.datetime = self.datetime.strip()
    elif self.type == ScheduleType.CRON:
      if not self.cron_expr or not self.cron_expr.strip():
        raise ValueError("Field 'cron-expr' is required when type is 'cron'.")
      if self.datetime is not None:
        raise ValueError("Field 'datetime' is not allowed when type is 'cron'.")
      self.cron_expr = " ".join(self.cron_expr.strip().split())

    if not self.file or not self.file.strip():
      raise ValueError("Field 'file' must be a non-empty '*.cmds' filename.")
    self.file = self.file.strip()
    return self


class ScheduleEntry(ScheduleItemConfig):
  """Runtime representation of a schedule entry returned by the REST API."""

  id: str
  scheduled: bool = False
  next_run_time: dt.datetime | None = None


class AddScheduleRequest(ScheduleItemConfig):
  """Request body for `POST /api/schedules`."""


class UpdateScheduleRequest(BaseModel):
  """Request body for `PATCH /api/schedules/{schedule_id}`."""

  model_config = ConfigDict(extra="forbid")

  active: bool


class UpdateTimezoneRequest(BaseModel):
  """Request body for `PUT /api/schedules/timezone`."""

  model_config = ConfigDict(extra="forbid")

  timezone: str


class SchedulesResponse(BaseModel):
  """Response body for `GET /api/schedules` and `POST /api/schedules/reload`."""

  timezone: str
  config_path: str
  schedules: list[ScheduleEntry] = Field(default_factory=list)
  available_scripts: list[str] = Field(default_factory=list)
  load_errors: list[str] = Field(default_factory=list)


class DeleteScheduleResponse(BaseModel):
  """Response body for `DELETE /api/schedules/{schedule_id}`."""

  deleted_id: str
