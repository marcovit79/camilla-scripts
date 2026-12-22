"""Command Pattern implementations wrapping MexalPuppet public methods."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import datetime
from enum import Enum
import re
from types import UnionType
from typing import Any, Literal, TypeVar, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticUndefined

from control.models import (
  CommandCategoryDefinition,
  CommandDefinition,
  CommandParamDefinition,
  CommandsResponse,
  JobStatus,
  ParamConstraints,
)
from utils.TmpDirCleaner import TmpDirCleaner


SUPPORTED_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d")

_CommandT = TypeVar("_CommandT", bound="Command")


class CommandCategory(str, Enum):
  """Logical command categories used to group commands in generated GUIs."""

  SESSION = "session"
  SETTINGS = "settings"
  EXPORTS = "exports"
  ARCHIVES = "archives"
  REPORTS = "reports"
  UTILITY = "utility"


CATEGORY_METADATA: dict[CommandCategory, CommandCategoryDefinition] = {
  CommandCategory.SESSION: CommandCategoryDefinition(
    id=CommandCategory.SESSION.value,
    label="Session",
    description="Browser lifecycle and Mexal authentication.",
    order=10,
  ),
  CommandCategory.SETTINGS: CommandCategoryDefinition(
    id=CommandCategory.SETTINGS.value,
    label="Folder & Runtime Settings",
    description="Manage download directories and automatic command retry behavior.",
    order=20,
  ),
  CommandCategory.EXPORTS: CommandCategoryDefinition(
    id=CommandCategory.EXPORTS.value,
    label="Company & Warehouse Exports",
    description="Select company accounting year and export inventory or warehouse journals.",
    order=30,
  ),
  CommandCategory.ARCHIVES: CommandCategoryDefinition(
    id=CommandCategory.ARCHIVES.value,
    label="CSV Archives",
    description="Export articles, aliases, suppliers, natures, and categories archives.",
    order=40,
  ),
  CommandCategory.REPORTS: CommandCategoryDefinition(
    id=CommandCategory.REPORTS.value,
    label="Reports & Messaging",
    description="Generate weekly Excel workbooks and send reports or custom messages via Telegram.",
    order=50,
  ),
  CommandCategory.UTILITY: CommandCategoryDefinition(
    id=CommandCategory.UTILITY.value,
    label="Utility & Flow Control",
    description="Queue error guards and temporary folder maintenance.",
    order=60,
  ),
}


def command_meta(
  *,
  label: str,
  description: str,
  category: CommandCategory,
  order: int = 100,
  advanced: bool = False,
  ui_variant: Literal["primary", "secondary", "success", "danger", "accent"] = "secondary",
) -> Callable[[type[_CommandT]], type[_CommandT]]:
  """Class decorator attaching GUI and API metadata annotations to a Command subclass."""

  def decorator(cls: type[_CommandT]) -> type[_CommandT]:
    cls.label = label
    cls.description = description
    cls.category = category
    cls.order = order
    cls.advanced = advanced
    cls.ui_variant = ui_variant
    return cls

  return decorator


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


def _humanize_identifier(identifier: str) -> str:
  return identifier.replace("_", " ").strip().title()


def _resolve_param_type(
  annotation: Any,
) -> tuple[Literal["string", "integer", "number", "boolean"], bool]:
  origin = get_origin(annotation)
  nullable = False
  base_type = annotation

  if origin in (Union, UnionType):
    args = get_args(annotation)
    non_none = [arg for arg in args if arg is not type(None)]
    nullable = len(non_none) < len(args)
    base_type = non_none[0] if non_none else str

  if base_type is bool:
    return "boolean", nullable
  if base_type is int:
    return "integer", nullable
  if base_type is float:
    return "number", nullable
  return "string", nullable


def _introspect_params(params_model: type[BaseModel]) -> list[CommandParamDefinition]:
  params: list[CommandParamDefinition] = []
  for field_name, field_info in params_model.model_fields.items():
    param_type, nullable = _resolve_param_type(field_info.annotation)
    required = field_info.is_required()
    default_val = (
      None
      if required or field_info.default is PydanticUndefined
      else field_info.default
    )

    min_val: int | float | None = None
    max_val: int | float | None = None
    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None

    for meta in field_info.metadata:
      ge = getattr(meta, "ge", None)
      if ge is not None:
        min_val = ge
      le = getattr(meta, "le", None)
      if le is not None:
        max_val = le
      min_len = getattr(meta, "min_length", None)
      if min_len is not None:
        min_length = min_len
      max_len = getattr(meta, "max_length", None)
      if max_len is not None:
        max_length = max_len
      pat = getattr(meta, "pattern", None)
      if pat is not None:
        pattern = pat

    extra = field_info.json_schema_extra
    param_format = extra.get("format") if isinstance(extra, dict) else None
    placeholder = extra.get("placeholder") if isinstance(extra, dict) else None

    params.append(
      CommandParamDefinition(
        name=field_name,
        label=field_info.title or _humanize_identifier(field_name),
        description=field_info.description or "",
        type=param_type,
        format=param_format,
        required=required,
        nullable=nullable,
        default=default_val,
        placeholder=placeholder,
        constraints=ParamConstraints(
          min=min_val,
          max=max_val,
          min_length=min_length,
          max_length=max_length,
          pattern=pattern,
        ),
      )
    )
  return params


class UnknownCommandError(KeyError):
  """Raised when a client requests a command name not in the registry."""


class EmptyParams(BaseModel):
  model_config = ConfigDict(extra="forbid")


class RefDateParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  ref_date: str | None = Field(
    default=None,
    title="Reference Date",
    description="Inventory reference date (defaults to today). Supports YYYY-MM-DD, DD/MM/YYYY, or YYYYMMDD.",
    json_schema_extra={"format": "date", "placeholder": "YYYY-MM-DD"},
  )

  @field_validator("ref_date")
  @classmethod
  def validate_ref_date(cls, value: str | None) -> str | None:
    dt = _parse_optional_date(value)
    return dt.strftime("%Y-%m-%d") if dt is not None else None


class ExportWarehouseJournalParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  ref_date: str | None = Field(
    default=None,
    title="Reference Date",
    description="Target date (defaults to today). Supports YYYY-MM-DD, DD/MM/YYYY, or YYYYMMDD.",
    json_schema_extra={"format": "date", "placeholder": "YYYY-MM-DD"},
  )
  all_month: bool = Field(
    default=False,
    title="Full Month",
    description="When enabled, export the entire month of the reference date instead of a single day.",
  )

  @field_validator("ref_date")
  @classmethod
  def validate_ref_date(cls, value: str | None) -> str | None:
    dt = _parse_optional_date(value)
    return dt.strftime("%Y-%m-%d") if dt is not None else None


class ChooseYearParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  year: int | None = Field(
    default=None,
    ge=1900,
    le=2100,
    title="Year",
    description="4-digit company accounting year between 1900 and 2100 (defaults to the current year).",
    json_schema_extra={"format": "year", "placeholder": "YYYY"},
  )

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
  target_dir: str = Field(
    ...,
    min_length=1,
    title="Target Directory",
    description="Destination directory path under the base download folder.",
    json_schema_extra={"format": "path", "placeholder": "e.g. 2026-12-17"},
  )
  create: bool = Field(
    default=True,
    title="Create If Missing",
    description="Create the directory automatically if it does not exist.",
  )


class SetDownloadSubdirParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  subdir: str = Field(
    ...,
    min_length=1,
    title="Subdirectory",
    description="Relative subfolder path under the base download folder.",
    json_schema_extra={"format": "path", "placeholder": "e.g. 2026-12-17 or batch/weekly"},
  )
  create: bool = Field(
    default=True,
    title="Create If Missing",
    description="Create the subdirectory automatically if it does not exist.",
  )


class ResetDownloadDirParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  ref_date: str | None = Field(
    default=None,
    title="Reference Date",
    description="Date used to build the YYYY-MM-DD folder name (defaults to today). Supports YYYY-MM-DD, DD/MM/YYYY, or YYYYMMDD.",
    json_schema_extra={"format": "date", "placeholder": "YYYY-MM-DD"},
  )
  create: bool = Field(
    default=True,
    title="Create If Missing",
    description="Create the folder automatically if it does not exist.",
  )

  @field_validator("ref_date")
  @classmethod
  def validate_ref_date(cls, value: str | None) -> str | None:
    dt = _parse_optional_date(value)
    return dt.strftime("%Y-%m-%d") if dt is not None else None


class SetRetryAttemptsParams(BaseModel):
  model_config = ConfigDict(extra="forbid")
  retry_attempts: int = Field(
    ...,
    ge=1,
    title="Retry Attempts",
    description="Maximum number of attempts for retryable commands (must be >= 1).",
    json_schema_extra={"placeholder": "1"},
  )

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
  message: str = Field(
    ...,
    min_length=1,
    max_length=4096,
    title="Message",
    description="Text message to send via Telegram (1 to 4096 characters).",
    json_schema_extra={"format": "text", "placeholder": "Telegram message..."},
  )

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
  count: int = Field(
    default=0,
    title="Count",
    description="Pending commands to remove if the previous command failed: >0 removes N, 0 removes all, <0 keeps |N|.",
    json_schema_extra={"placeholder": "0"},
  )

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
  target_dir: str | None = Field(
    default=None,
    title="Target Directory",
    description="Optional subdirectory inside the temporary folder (/app/files/tmp) to clean (defaults to the entire tmp folder).",
    json_schema_extra={"format": "path", "placeholder": "/app/files/tmp/..."},
  )

  @model_validator(mode="after")
  def validate_tmp_dir_child(self) -> ClearTmpDirParams:
    cleaner = TmpDirCleaner()
    self.target_dir = cleaner.validate_target_dir(self.target_dir)
    return self


class Command(ABC):
  """Abstract base class for a queued MexalPuppet command."""

  name: str = ""
  label: str = ""
  description: str = ""
  category: CommandCategory | None = None
  order: int = 100
  advanced: bool = False
  ui_variant: str = "secondary"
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

  def to_definition(self) -> CommandDefinition:
    """Builds a GUI/API-ready metadata definition from command and parameter annotations."""
    if self.category is None:
      raise ValueError(f"Command '{self.name}' must define a valid `category`.")
    description = (self.description or (self.__class__.__doc__ or "")).strip()
    label = (self.label or _humanize_identifier(self.name)).strip()
    return CommandDefinition(
      name=self.name,
      label=label,
      description=description,
      category=self.category.value,
      order=self.order,
      advanced=self.advanced,
      ui_variant=self.ui_variant,
      retryable=self.retryable,
      mutates_state=self.mutates_state,
      mutates_download_dir=self.mutates_download_dir,
      params=_introspect_params(self.params_model),
      params_schema=self.params_model.model_json_schema(),
    )


def _download_dir_payload(puppet: Any) -> dict[str, Any]:
  return {
    "base_download_dir": puppet.base_download_dir,
    "download_dir": puppet.download_dir,
    "download_subdir": puppet.get_download_subdir(),
  }


@command_meta(
  label="Reopen Browser",
  description="Reopen the Firefox browser session if it is closed or unresponsive.",
  category=CommandCategory.SESSION,
  order=10,
  ui_variant="secondary",
)
class ReopenBrowserCommand(Command):
  name = "reopen_browser"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    reopened = bool(puppet.reopen_browser_if_needed())
    return {
      "action": self.name,
      "reopened": reopened,
      "browser_alive": bool(puppet.is_browser_alive()),
    }


@command_meta(
  label="Open Login Page",
  description="Navigate the browser to the Mexal Passgo login page.",
  category=CommandCategory.SESSION,
  order=20,
  ui_variant="primary",
)
class OpenLoginCommand(Command):
  name = "open_login"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.go_to_login_page()
    return {"action": self.name}


@command_meta(
  label="Login",
  description="Authenticate into Mexal and select the configured user role.",
  category=CommandCategory.SESSION,
  order=30,
  ui_variant="success",
)
class LoginCommand(Command):
  name = "login"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.do_login_and_choose_role()
    return {"action": self.name}


@command_meta(
  label="Logout",
  description="Log out of the active Mexal session.",
  category=CommandCategory.SESSION,
  order=40,
  ui_variant="danger",
)
class LogoutCommand(Command):
  name = "logout"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.do_logout()
    return {"action": self.name}


@command_meta(
  label="Choose Year",
  description="Switch the active Mexal company accounting year.",
  category=CommandCategory.EXPORTS,
  order=10,
  ui_variant="primary",
)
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


@command_meta(
  label="Export Inventory",
  description="Export the warehouse inventory report as of the reference date and convert it to CSV.",
  category=CommandCategory.EXPORTS,
  order=20,
  ui_variant="primary",
)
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


@command_meta(
  label="Export Warehouse Journal",
  description="Export the warehouse journal for a single reference date or an entire month.",
  category=CommandCategory.EXPORTS,
  order=30,
  ui_variant="primary",
)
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


@command_meta(
  label="Export Articles Archive",
  description="Export the articles master data and price list CSV archives.",
  category=CommandCategory.ARCHIVES,
  order=10,
  ui_variant="secondary",
)
class ExportArticlesArchiveCommand(Command):
  name = "export_archivi_articoli"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_archivi_articoli()
    return {"action": self.name, "download_dir": puppet.download_dir}


@command_meta(
  label="Export Alias Archive",
  description="Export the article aliases CSV archive.",
  category=CommandCategory.ARCHIVES,
  order=20,
  ui_variant="secondary",
)
class ExportAliasArchiveCommand(Command):
  name = "export_archivi_alias"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_archivi_alias()
    return {"action": self.name, "download_dir": puppet.download_dir}


@command_meta(
  label="Export Suppliers Archive",
  description="Export the suppliers (fornitori) CSV archive.",
  category=CommandCategory.ARCHIVES,
  order=30,
  ui_variant="secondary",
)
class ExportFornitoriArchiveCommand(Command):
  name = "export_archivi_fornitori"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_archivi_fornitori()
    return {"action": self.name, "download_dir": puppet.download_dir}


@command_meta(
  label="Export Article Natures",
  description="Export the article natures table and convert it to CSV.",
  category=CommandCategory.ARCHIVES,
  order=40,
  ui_variant="secondary",
)
class ExportArticlesNatureCommand(Command):
  name = "export_articles_nature"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_articles_nature()
    return {"action": self.name, "download_dir": puppet.download_dir}


@command_meta(
  label="Export Article Categories",
  description="Export the article categories table and convert it to CSV.",
  category=CommandCategory.ARCHIVES,
  order=50,
  ui_variant="secondary",
)
class ExportArticlesCategoriesCommand(Command):
  name = "export_articles_categories"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.export_articles_categories()
    return {"action": self.name, "download_dir": puppet.download_dir}


@command_meta(
  label="Generate Weekly XLSX",
  description="Build the weekly Excel workbooks from the exported CSV files.",
  category=CommandCategory.REPORTS,
  order=10,
  ui_variant="accent",
)
class GenerateXlsxFilesCommand(Command):
  name = "generate_xlsx_files"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.generate_xlsx_files()
    return {"action": self.name, "download_dir": puppet.download_dir}


@command_meta(
  label="Send Reports",
  description="Send the generated weekly Excel reports via Telegram.",
  category=CommandCategory.REPORTS,
  order=20,
  ui_variant="accent",
)
class SendReportsCommand(Command):
  name = "send_reports"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    puppet.send_reports()
    return {"action": self.name, "download_dir": puppet.download_dir}


@command_meta(
  label="Send Telegram Message",
  description="Send a custom text message via the configured Telegram bot.",
  category=CommandCategory.REPORTS,
  order=30,
  ui_variant="accent",
)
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


@command_meta(
  label="Get Download Folder",
  description="Return the current base and active download directory paths.",
  category=CommandCategory.SETTINGS,
  order=40,
  advanced=True,
  ui_variant="secondary",
)
class GetDownloadDirCommand(Command):
  name = "get_download_dir"
  retryable = False

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    return _download_dir_payload(puppet)


@command_meta(
  label="Set Download Directory",
  description="Set the active download directory using an explicit path within the base download folder.",
  category=CommandCategory.SETTINGS,
  order=50,
  advanced=True,
  ui_variant="secondary",
)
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


@command_meta(
  label="Set Download Folder",
  description="Switch the active download folder to a relative subdirectory under the base download folder.",
  category=CommandCategory.SETTINGS,
  order=10,
  ui_variant="primary",
)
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


@command_meta(
  label="Reset Download Folder",
  description="Reset the active download folder to a YYYY-MM-DD folder (defaults to today).",
  category=CommandCategory.SETTINGS,
  order=20,
  ui_variant="secondary",
)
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


@command_meta(
  label="Set Retry Attempts",
  description="Configure the maximum number of attempts for retryable commands.",
  category=CommandCategory.SETTINGS,
  order=30,
  ui_variant="primary",
)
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


@command_meta(
  label="Clear Queue on Error",
  description="Conditionally remove pending queued commands if the immediately preceding command failed.",
  category=CommandCategory.UTILITY,
  order=10,
  ui_variant="secondary",
)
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


@command_meta(
  label="Clear Temporary Folder",
  description="Delete files and subdirectories inside the temporary folder (/app/files/tmp or a specified child folder).",
  category=CommandCategory.UTILITY,
  order=20,
  ui_variant="secondary",
)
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
    if not isinstance(command.category, CommandCategory) or command.category not in CATEGORY_METADATA:
      raise ValueError(
        f"Command '{command.name}' must define a valid `CommandCategory` in `CATEGORY_METADATA`."
      )
    description = (command.description or (command.__class__.__doc__ or "")).strip()
    if not description:
      raise ValueError(f"Command '{command.name}' must define a non-empty `description`.")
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

  def describe_command(self, name: str) -> CommandDefinition:
    return self.get(name).to_definition()

  def list_command_definitions(
    self,
    category: CommandCategory | None = None,
    include_advanced: bool = True,
  ) -> CommandsResponse:
    definitions: list[CommandDefinition] = []
    for cmd in self._commands.values():
      if category is not None and cmd.category != category:
        continue
      if not include_advanced and cmd.advanced:
        continue
      definitions.append(cmd.to_definition())

    category_order = {cat.value: meta.order for cat, meta in CATEGORY_METADATA.items()}
    definitions.sort(
      key=lambda item: (category_order.get(item.category, 999), item.order, item.name)
    )

    if category is not None:
      categories = [CATEGORY_METADATA[category]]
    else:
      used_category_ids = {item.category for item in definitions}
      categories = sorted(
        (
          meta
          for meta in CATEGORY_METADATA.values()
          if meta.id in used_category_ids
        ),
        key=lambda meta: (meta.order, meta.id),
      )

    return CommandsResponse(categories=categories, commands=definitions)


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
