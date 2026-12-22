"""Multiline command script parser and validator backed by CommandRegistry."""

from __future__ import annotations

from datetime import datetime
import shlex
from typing import Any

from pydantic import ValidationError

from control.commands import CommandRegistry, UnknownCommandError
from control.models import (
  ParsedScriptCommand,
  ScriptLineError,
  ScriptValidateResponse,
)


class ScriptParseError(ValueError):
  """Raised when one or more lines in a command script fail validation."""

  def __init__(self, errors: list[ScriptLineError]) -> None:
    self.errors = errors
    summary = "; ".join(f"line {err.line}: {err.message}" for err in errors)
    super().__init__(summary or "Script validation failed.")


def _format_validation_error(exc: ValidationError) -> str:
  parts: list[str] = []
  for err in exc.errors():
    loc = ".".join(str(part) for part in err.get("loc", ()))
    msg = str(err.get("msg", "Invalid value"))
    if msg.startswith("Value error, "):
      msg = msg[len("Value error, "):]
    parts.append(f"{loc}: {msg}" if loc else msg)
  return "; ".join(parts) if parts else str(exc)


class ScriptParser:
  """Parses and validates multiline command scripts against a CommandRegistry."""

  def __init__(self, registry: CommandRegistry) -> None:
    self._registry = registry

  def resolve_variables(self, now: datetime | None = None) -> dict[str, str]:
    dt = now or datetime.now()
    return {
      "YYYY": dt.strftime("%Y"),
      "MM": dt.strftime("%m"),
      "DD": dt.strftime("%d"),
    }

  def expand_variables(
    self,
    script: str,
    now: datetime | None = None,
  ) -> tuple[str, dict[str, str]]:
    variables = self.resolve_variables(now=now)
    expanded = (
      script.replace("${YYYY}", variables["YYYY"])
      .replace("${MM}", variables["MM"])
      .replace("${DD}", variables["DD"])
    )
    return expanded, variables

  def _parse_all(
    self,
    script: str,
    now: datetime | None = None,
  ) -> tuple[list[ParsedScriptCommand], list[ScriptLineError], dict[str, str]]:
    if not isinstance(script, str):
      raise ValueError("Script must be a string.")

    expanded, variables = self.expand_variables(script, now=now)
    parsed_commands: list[ParsedScriptCommand] = []
    errors: list[ScriptLineError] = []

    for line_no, raw_line in enumerate(expanded.splitlines(), start=1):
      stripped = raw_line.strip()
      if not stripped or stripped.startswith("#"):
        continue

      try:
        tokens = shlex.split(raw_line, comments=False, posix=True)
      except ValueError as exc:
        errors.append(
          ScriptLineError(
            line=line_no,
            column=1,
            raw_line=raw_line,
            code="SYNTAX_ERROR",
            message=str(exc),
          )
        )
        continue

      if not tokens:
        continue

      cmd_name = tokens[0]
      raw_params: dict[str, Any] = {}
      line_has_error = False

      for token in tokens[1:]:
        if "=" not in token:
          col = raw_line.find(token)
          errors.append(
            ScriptLineError(
              line=line_no,
              column=col + 1 if col >= 0 else 1,
              raw_line=raw_line,
              code="SYNTAX_ERROR",
              message=(
                f"Invalid parameter token '{token}': "
                "expected '<param_name>=<param_value>'."
              ),
            )
          )
          line_has_error = True
          continue

        param_name, param_value = token.split("=", 1)
        param_name = param_name.strip()
        if not param_name:
          col = raw_line.find(token)
          errors.append(
            ScriptLineError(
              line=line_no,
              column=col + 1 if col >= 0 else 1,
              raw_line=raw_line,
              code="SYNTAX_ERROR",
              message="Empty parameter name before '='.",
            )
          )
          line_has_error = True
          continue

        if param_name in raw_params:
          col = raw_line.find(param_name)
          errors.append(
            ScriptLineError(
              line=line_no,
              column=col + 1 if col >= 0 else 1,
              raw_line=raw_line,
              code="DUPLICATE_PARAM",
              message=f"Duplicate parameter '{param_name}'.",
            )
          )
          line_has_error = True
          continue

        raw_params[param_name] = param_value

      if line_has_error:
        continue

      try:
        cmd, validated = self._registry.validate(cmd_name, raw_params)
      except UnknownCommandError as exc:
        col = raw_line.find(cmd_name)
        errors.append(
          ScriptLineError(
            line=line_no,
            column=col + 1 if col >= 0 else 1,
            raw_line=raw_line,
            code="UNKNOWN_COMMAND",
            message=str(exc),
          )
        )
        continue
      except ValidationError as exc:
        errors.append(
          ScriptLineError(
            line=line_no,
            column=1,
            raw_line=raw_line,
            code="VALIDATION_ERROR",
            message=_format_validation_error(exc),
          )
        )
        continue
      except ValueError as exc:
        errors.append(
          ScriptLineError(
            line=line_no,
            column=1,
            raw_line=raw_line,
            code="VALIDATION_ERROR",
            message=str(exc),
          )
        )
        continue

      parsed_commands.append(
        ParsedScriptCommand(
          line=line_no,
          cmd=cmd.name,
          params=validated.model_dump(mode="json", exclude_unset=True),
        )
      )

    return parsed_commands, errors, variables

  def validate(
    self,
    script: str,
    now: datetime | None = None,
  ) -> ScriptValidateResponse:
    parsed_commands, errors, variables = self._parse_all(script, now=now)
    return ScriptValidateResponse(
      valid=len(errors) == 0,
      command_count=len(parsed_commands),
      resolved_variables=variables,
      errors=errors,
    )

  def parse(
    self,
    script: str,
    now: datetime | None = None,
  ) -> list[ParsedScriptCommand]:
    parsed_commands, errors, _ = self._parse_all(script, now=now)
    if errors:
      raise ScriptParseError(errors)
    return parsed_commands
