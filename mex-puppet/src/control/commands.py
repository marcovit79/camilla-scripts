"""Command Pattern implementations wrapping MexalPuppet public methods."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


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


class Command(ABC):
  """Abstract base class for a queued MexalPuppet command."""

  name: str = ""
  params_model: type[BaseModel] = EmptyParams
  mutates_download_dir: bool = False

  @abstractmethod
  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    """Executes the command against `puppet` and returns a JSON-serializable result dict."""


def _download_dir_payload(puppet: Any) -> dict[str, Any]:
  return {
    "base_download_dir": puppet.base_download_dir,
    "download_dir": puppet.download_dir,
    "download_subdir": puppet.get_download_subdir(),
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


class GetDownloadDirCommand(Command):
  name = "get_download_dir"

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    return _download_dir_payload(puppet)


class SetDownloadDirCommand(Command):
  name = "set_download_dir"
  params_model = SetDownloadDirParams
  mutates_download_dir = True

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, SetDownloadDirParams)
    puppet.set_download_dir(params.target_dir, create=params.create)
    return _download_dir_payload(puppet)


class SetDownloadSubdirCommand(Command):
  name = "set_download_subdir"
  params_model = SetDownloadSubdirParams
  mutates_download_dir = True

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, SetDownloadSubdirParams)
    puppet.set_download_subdir(params.subdir, create=params.create)
    return _download_dir_payload(puppet)


class ResetDownloadDirCommand(Command):
  name = "reset_download_dir"
  params_model = ResetDownloadDirParams
  mutates_download_dir = True

  def execute(self, puppet: Any, params: BaseModel) -> dict[str, Any]:
    assert isinstance(params, ResetDownloadDirParams)
    ref_dt = _parse_optional_date(params.ref_date)
    puppet.reset_download_dir(ref_date=ref_dt, create=params.create)
    return _download_dir_payload(puppet)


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
    OpenLoginCommand(),
    LoginCommand(),
    LogoutCommand(),
    ExportInventoryCommand(),
    ExportArticlesArchiveCommand(),
    ExportAliasArchiveCommand(),
    ExportFornitoriArchiveCommand(),
    ExportArticlesNatureCommand(),
    ExportArticlesCategoriesCommand(),
    GenerateXlsxFilesCommand(),
    SendReportsCommand(),
    GetDownloadDirCommand(),
    SetDownloadDirCommand(),
    SetDownloadSubdirCommand(),
    ResetDownloadDirCommand(),
  ):
    registry.register(command)
  return registry
