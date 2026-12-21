"""Command Pattern implementations wrapping MexalPuppet public methods."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from control.models import JobStatus
from utils.TmpDirCleaner import TmpDirCleaner


SUPPORTED_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d")


def _parse_optional_date(value: str | None) -> datetime | None:
  if value is None:
    return None
  cleaned = str(value).strip()
  if not cleaned:
    return None
  for fmt in SUPPORTED_DATE_FORMATS:
    try:
      return datetime.strptime(cleaned, fmt)
    except ValueError:
      continue
  raise ValueError(
    f"Invalid date '{value}'. Supported formats: YYYY-MM-DD, DD/MM/YYYY, YYYYMMDD."
  )


class UnknownCommandError(KeyError):
  """Raised when a client requests a command name not in the registry."""


class EmptyParams(BaseModel):
  model_config = ConfigDict(extra="forbid")


class RefDateParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  ref_date: str | None = None

  @field_validator("ref_date")
  @classmethod
  def validate_ref_date(cls, value: str | None) -> str | None:
    dt = _parse_optional_date(value)
    return dt.strftime("%Y-%m-%d") if dt is not None else None


class ExportWarehouseJournalParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  ref_date: str | None = None
  all_month: bool = False

  @field_validator("ref_date")
  @classmethod
  def validate_ref_date(cls, value: str | None) -> str | None:
    dt = _parse_optional_date(value)
    return dt.strftime("%Y-%m-%d") if dt is not None else None


class ChooseYearParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  year: int | None = None

  @field_validator("year", mode="before")
  @classmethod
  def validate_year(cls, value: Any) -> int | None:
    if value is None:
      return None
    if isinstance(value, bool) or isinstance(value, float):
      raise ValueError("year must be a 4-digit integer (e.g. 2026).")
    if isinstance(value, str):
      cleaned = value.strip()
      if not cleaned:
        return None
      if not cleaned.isdigit():
        raise ValueError("year must be a 4-digit integer (e.g. 2026).")
      value = int(cleaned)
    if not isinstance(value, int) or value < 1900 or value > 2100:
      raise ValueError("year must be a 4-digit integer between 1900 and 2100.")
    return value


class SetDownloadDirParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  target_dir: str
  create: bool = True


class SetDownloadSubdirParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  subdir: str
  create: bool = True


class ResetDownloadDirParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  ref_date: str | None = None
  create: bool = True

  @field_validator("ref_date")
  @classmethod
  def validate_ref_date(cls, value: str | None) -> str | None:
    dt = _parse_optional_date(value)
    return dt.strftime("%Y-%m-%d") if dt is not None else None


class SetRetryAttemptsParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  retry_attempts: int

  @field_validator("retry_attempts", mode="before")
  @classmethod
  def validate_retry_attempts(cls, value: Any) -> int:
    if isinstance(value, bool):
      raise ValueError("retry_attempts must be a positive integer (>= 1).")
    if isinstance(value, float):
      raise ValueError("retry_attempts must be a positive integer (>= 1).")
    if isinstance(value, str):
      cleaned = value.strip()
      if not cleaned or not cleaned.isdigit():
        raise ValueError("retry_attempts must be a positive integer (>= 1).")
      value = int(cleaned)
    if not isinstance(value, int) or value < 1:
      raise ValueError("retry_attempts must be a positive integer (>= 1).")
    return value


class SendTelegramMessageParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  message: str

  @field_validator("message", mode="before")
  @classmethod
  def validate_message(cls, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
      raise ValueError("message must be a non-empty string.")
    if len(value) > 4096:
      raise ValueError("message must not exceed 4096 characters.")
    return value


class ClearQueueOnErrorParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  count: int = 0

  @field_validator("count", mode="before")
  @classmethod
  def validate_count(cls, value: Any) -> int:
    if isinstance(value, bool) or isinstance(value, float):
      raise ValueError("count must be an integer.")
    if isinstance(value, str):
      cleaned = value.strip()
      if not cleaned or not re.fullmatch(r"[+-]?\d+", cleaned):
        raise ValueError("count must be an integer.")
      value = int(cleaned)
    if not isinstance(value, int):
      raise ValueError("count must be an integer.")
    return value


class ClearTmpDirParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  target_dir: str | None = None

  @model_validator(mode="after")
  def validate_tmp_dir_child(self) -> ClearTmpDirParams:
    cleaner = TmpDirCleaner()
    self.target_dir = cleaner.validate_target_dir(self.target_dir)
    return self


class Command(ABC):
  """Abstract base class for a queued MexalPuppet command."""

  name: str = ""
  params_model: type[BaseModel] = EmptyParams
  mutates_download_dir: bool = False
  mutates_state: bool = False
  retryable: bool = True
  skip_dev_reload: bool = False

  @abstractmethod
  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    """Executes the command against `puppet` and returns a JSON-serializable result dict."""

  def run(
    self,
    puppet: Any,
    params: BaseModel,
    queue_manager: Any = None,
  ) -> dict[str, Any]:
    """Entry point used by CommandQueueManager; commands needing queue_manager can override."""
    return self.execute(puppet, params)


def _download_dir_payload(puppet: Any) -> dict[str, Any]:
  return {
    "base_download_dir": puppet.base_download_dir,
    "download_dir": puppet.download_dir,
    "download_subdir": puppet.get_download_subdir(),
  }


class ReopenBrowserCommand(Command):
  name = "reopen_browser"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    reopened = bool(puppet.reopen_browser_if_needed())
    return {
      "action": self.name,
      "reopened": reopened,
      "browser_alive": bool(puppet.is_browser_alive()),
    }


class OpenLoginCommand(Command):
  name = "open_login"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.go_to_login_page()
    return {"action": self.name}


class LoginCommand(Command):
  name = "login"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.do_login_and_choose_role()
    return {"action": self.name}


class LogoutCommand(Command):
  name = "logout"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.do_logout()
    return {"action": self.name}


class ChooseYearCommand(Command):
  name = "choose_year"
  params_model = ChooseYearParams

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, ChooseYearParams)
    resolved_year = params.year if params.year is not None else datetime.now().year
    puppet.choose_year(resolved_year)
    return {
      "action": self.name,
      "year": resolved_year,
    }


class ExportInventoryCommand(Command):
  name = "export_inventario"
  params_model = RefDateParams

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, RefDateParams)
    ref_dt = _parse_optional_date(params.ref_date)
    puppet.export_inventario(ref_dt)
    return {
      "action": self.name,
      "ref_date": (ref_dt or datetime.now()).strftime("%Y-%m-%d"),
      "download_dir": puppet.download_dir,
    }


class ExportWarehouseJournalCommand(Command):
  name = "export_warehouse_journal"
  params_model = ExportWarehouseJournalParams

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, ExportWarehouseJournalParams)
    ref_dt = _parse_optional_date(params.ref_date)
    puppet.export_warehouse_journal(ref_dt, all_month=params.all_month)
    return {
      "action": self.name,
      "ref_date": (ref_dt or datetime.now()).strftime("%Y-%m-%d"),
      "all_month": params.all_month,
      "download_dir": puppet.download_dir,
    }


class ExportArticlesArchiveCommand(Command):
  name = "export_archivi_articoli"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_archivi_articoli()
    return {"action": self.name, "download_dir": puppet.download_dir}


class ExportAliasArchiveCommand(Command):
  name = "export_archivi_alias"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_archivi_alias()
    return {"action": self.name, "download_dir": puppet.download_dir}


class ExportFornitoriArchiveCommand(Command):
  name = "export_archivi_fornitori"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_archivi_fornitori()
    return {"action": self.name, "download_dir": puppet.download_dir}


class ExportArticlesNatureCommand(Command):
  name = "export_articles_nature"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_articles_nature()
    return {"action": self.name, "download_dir": puppet.download_dir}


class ExportArticlesCategoriesCommand(Command):
  name = "export_articles_categories"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_articles_categories()
    return {"action": self.name, "download_dir": puppet.download_dir}


class GenerateXlsxFilesCommand(Command):
  name = "generate_xlsx_files"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.generate_xlsx_files()
    return {"action": self.name, "download_dir": puppet.download_dir}


class SendReportsCommand(Command):
  name = "send_reports"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.send_reports()
    return {"action": self.name, "download_dir": puppet.download_dir}


class SendTelegramMessageCommand(Command):
  name = "send_telegram_message"
  params_model = SendTelegramMessageParams

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, SendTelegramMessageParams)
    puppet.send_telegram_message(params.message)
    return {
      "action": self.name,
      "message_length": len(params.message),
    }


class GetDownloadDirCommand(Command):
  name = "get_download_dir"
  retryable = False

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    return _download_dir_payload(puppet)


class SetDownloadDirCommand(Command):
  name = "set_download_dir"
  params_model = SetDownloadDirParams
  mutates_download_dir = True
  mutates_state = True
  retryable = False

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, SetDownloadDirParams)
    puppet.set_download_dir(params.target_dir, create=params.create)
    return _download_dir_payload(puppet)


class SetDownloadSubdirCommand(Command):
  name = "set_download_subdir"
  params_model = SetDownloadSubdirParams
  mutates_download_dir = True
  mutates_state = True
  retryable = False

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, SetDownloadSubdirParams)
    puppet.set_download_subdir(params.subdir, create=params.create)
    return _download_dir_payload(puppet)


class ResetDownloadDirCommand(Command):
  name = "reset_download_dir"
  params_model = ResetDownloadDirParams
  mutates_download_dir = True
  mutates_state = True
  retryable = False

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, ResetDownloadDirParams)
    ref_dt = _parse_optional_date(params.ref_date)
    puppet.reset_download_dir(ref_date=ref_dt, create=params.create)
    return _download_dir_payload(puppet)


class SetRetryAttemptsCommand(Command):
  name = "set_retry_attempts"
  params_model = SetRetryAttemptsParams
  mutates_state = True
  retryable = False

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    raise RuntimeError("SetRetryAttemptsCommand requires queue_manager via run().")

  def run(
    self,
    puppet: Any,
    params: BaseModel,
    queue_manager: Any = None,
  ) -> dict[str, Any]:
    assert isinstance(params, SetRetryAttemptsParams)
    if queue_manager is None:
      raise RuntimeError("queue_manager is required to update retryAttempts.")
    queue_manager.retryAttempts = params.retry_attempts
    logger = getattr(puppet, "logger", None)
    if logger is not None:
      logger.info(f"Command retryAttempts set to {queue_manager.retryAttempts}.")
    return {
      "action": self.name,
      "retry_attempts": queue_manager.retryAttempts,
    }


class ClearQueueOnErrorCommand(Command):
  name = "clear_queue_on_error"
  params_model = ClearQueueOnErrorParams
  retryable = False
  skip_dev_reload = True

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    return {
      "action": self.name,
      "triggered": False,
      "count": getattr(params, "count", 0),
      "removed_count": 0,
      "removed_ids": [],
      "remaining_count": 0,
      "warning": "ClearQueueOnErrorCommand requires queue_manager via run().",
    }

  def run(
    self,
    puppet: Any,
    params: BaseModel,
    queue_manager: Any = None,
  ) -> dict[str, Any]:
    count = getattr(params, "count", 0)
    logger = getattr(puppet, "logger", None)
    try:
      if queue_manager is None:
        if logger is not None:
          logger.warn("clear_queue_on_error skipped: queue_manager is unavailable.")
        return {
          "action": self.name,
          "triggered": False,
          "count": count,
          "removed_count": 0,
          "removed_ids": [],
          "remaining_count": 0,
          "warning": "queue_manager is unavailable.",
        }

      last_job = queue_manager.get_last_executed_job()
      if last_job is None or last_job.status != JobStatus.FAILED:
        remaining = queue_manager.pending_count()
        last_status = last_job.status.value if last_job is not None else None
        if logger is not None:
          logger.info(
            f"clear_queue_on_error (count={count}): last executed command did not fail "
            f"(status={last_status}); queue untouched ({remaining} pending)."
          )
        return {
          "action": self.name,
          "triggered": False,
          "last_job_id": last_job.job_id if last_job is not None else None,
          "last_job_cmd": last_job.cmd if last_job is not None else None,
          "last_job_status": last_status,
          "count": count,
          "removed_count": 0,
          "removed_ids": [],
          "remaining_count": remaining,
        }

      removed_ids, remaining = queue_manager.clear_pending_count(count)
      if logger is not None:
        logger.warn(
          f"clear_queue_on_error (count={count}): previous command '{last_job.cmd}' "
          f"({last_job.job_id}) failed; removed {len(removed_ids)} pending command(s), "
          f"{remaining} remaining."
        )
      return {
        "action": self.name,
        "triggered": True,
        "last_job_id": last_job.job_id,
        "last_job_cmd": last_job.cmd,
        "last_job_status": last_job.status.value,
        "count": count,
        "removed_count": len(removed_ids),
        "removed_ids": removed_ids,
        "remaining_count": remaining,
      }
    except Exception as exc:
      if logger is not None:
        try:
          logger.warn(f"clear_queue_on_error suppressed internal error: {exc}")
        except Exception:
          pass
      return {
        "action": self.name,
        "triggered": False,
        "count": count,
        "removed_count": 0,
        "removed_ids": [],
        "remaining_count": 0,
        "warning": str(exc),
      }


class ClearTmpDirCommand(Command):
  name = "clear_tmp_dir"
  params_model = ClearTmpDirParams
  retryable = False

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, ClearTmpDirParams)
    summary = puppet.clean_tmp_dir(target_dir=params.target_dir)
    return {
      "action": self.name,
      **(summary or {}),
    }


class CommandRegistry:
  """Registry mapping command names to concrete Command instances."""

  def __init__(self) -> None:
    self._commands: dict[str, Command] = {}

  def register(self, command: Command) -> None:
    if not command.name:
      raise ValueError("Command must define a non-empty `name`.")
    self._commands[command.name] = command

  def get(self, name: str) -> Command:
    cmd = self._commands.get(name)
    if cmd is None:
      raise UnknownCommandError(f"Unknown command: '{name}'.")
    return cmd

  def validate(
    self,
    name: str,
    raw_params: dict[str, Any] | None = None,
  ) -> tuple[Command, BaseModel]:
    cmd = self.get(name)
    if raw_params is None:
      raw_params = {}
    if not isinstance(raw_params, dict):
      raise ValueError("Command `params` must be a JSON object.")
    validated = cmd.params_model.model_validate(raw_params)
    return cmd, validated

  def list_commands(self) -> list[str]:
    return list(self._commands.keys())


def build_default_registry() -> CommandRegistry:
  registry = CommandRegistry()
  for command in (
    ReopenBrowserCommand(),
    OpenLoginCommand(),
    LoginCommand(),
    LogoutCommand(),
    ChooseYearCommand(),
    ExportInventoryCommand(),
    ExportWarehouseJournalCommand(),
    ExportArticlesArchiveCommand(),
    ExportAliasArchiveCommand(),
    ExportFornitoriArchiveCommand(),
    ExportArticlesNatureCommand(),
    ExportArticlesCategoriesCommand(),
    GenerateXlsxFilesCommand(),
    SendReportsCommand(),
    SendTelegramMessageCommand(),
    GetDownloadDirCommand(),
    SetDownloadDirCommand(),
    SetDownloadSubdirCommand(),
    ResetDownloadDirCommand(),
    SetRetryAttemptsCommand(),
    ClearQueueOnErrorCommand(),
    ClearTmpDirCommand(),
  ):
    registry.register(command)
  return registry
