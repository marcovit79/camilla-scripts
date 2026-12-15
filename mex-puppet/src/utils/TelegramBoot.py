"""TelegramBoot utility for sending files and text messages via the Telegram Bot API."""

from __future__ import annotations

import os
from typing import Any

import requests


class TelegramBoot:
  """
  Lightweight Telegram Bot API client for uploading files via `sendDocument`
  and sending text messages via `sendMessage`.

  Reads configuration from environment variables:
  - `TELEGRAM_BOOT_NAME`: Bot username / display name.
  - `TELEGRAM_BOOT_KEY`: Bot API token issued by @BotFather.
  - `TELEGRAM_DESTINATION_ID`: Recipient user or group chat ID.
  """

  TELEGRAM_API_BASE_URL = "https://api.telegram.org"
  MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB Telegram Bot API limit
  MAX_MESSAGE_LENGTH = 4096  # Telegram Bot API sendMessage text limit

  def __init__(
    self,
    logger=None,
    destination_id: str | None = None,
    timeout_sec: int = 120,
  ):
    self.logger = logger
    self.timeout_sec = int(timeout_sec)

    self.bot_name = os.environ.get("TELEGRAM_BOOT_NAME", "").strip()
    self.bot_key = os.environ.get("TELEGRAM_BOOT_KEY", "").strip()
    self.destination_id = (
      str(destination_id).strip()
      if destination_id is not None
      else os.environ.get("TELEGRAM_DESTINATION_ID", "").strip()
    )

    if not self.bot_name:
      raise ValueError("Environment variable TELEGRAM_BOOT_NAME must be set.")
    if not self.bot_key:
      raise ValueError("Environment variable TELEGRAM_BOOT_KEY must be set.")

  def _log_info(self, message: str) -> None:
    if self.logger is not None:
      self.logger.info(message)

  def _resolve_chat_id(self, destination_id: str | None = None) -> str:
    target_chat_id = (
      str(destination_id).strip() if destination_id is not None else self.destination_id
    )
    if not target_chat_id:
      raise ValueError("Environment variable TELEGRAM_DESTINATION_ID must be set.")
    return target_chat_id

  @staticmethod
  def _parse_response(response: requests.Response, action: str) -> dict[str, Any]:
    try:
      payload = response.json()
    except ValueError as exc:
      raise RuntimeError(
        f"Telegram API returned non-JSON response (HTTP {response.status_code}): {response.text[:300]}"
      ) from exc

    if response.status_code != 200 or not payload.get("ok"):
      description = payload.get("description", response.text[:300])
      raise RuntimeError(
        f"Telegram API {action} failed (HTTP {response.status_code}): {description}"
      )

    return payload

  def send_message(
    self,
    message: str,
    destination_id: str | None = None,
  ) -> dict[str, Any]:
    """
    Sends a plain text `message` to Telegram using the Bot API `sendMessage` endpoint.
    Uses `destination_id` if provided, otherwise falls back to
    `TELEGRAM_DESTINATION_ID`.
    """
    target_chat_id = self._resolve_chat_id(destination_id)

    if not isinstance(message, str) or not message.strip():
      raise ValueError("Message must be a non-empty string.")
    if len(message) > self.MAX_MESSAGE_LENGTH:
      raise ValueError(
        f"Message length ({len(message)}) exceeds Telegram Bot API's {self.MAX_MESSAGE_LENGTH}-character limit."
      )

    url = f"{self.TELEGRAM_API_BASE_URL}/bot{self.bot_key}/sendMessage"
    self._log_info(
      f"Sending Telegram text message ({len(message)} chars) via bot '{self.bot_name}' to chat '{target_chat_id}' ..."
    )

    response = requests.post(
      url,
      json={"chat_id": target_chat_id, "text": message},
      timeout=self.timeout_sec,
    )
    return self._parse_response(response, "sendMessage")

  def send_file(
    self,
    file_path: str,
    caption: str | None = None,
    destination_id: str | None = None,
  ) -> dict[str, Any]:
    """
    Uploads `file_path` to Telegram using the Bot API `sendDocument` endpoint.
    Uses `destination_id` if provided, otherwise falls back to
    `TELEGRAM_DESTINATION_ID`.
    """
    target_chat_id = self._resolve_chat_id(destination_id)

    if not file_path or not os.path.isfile(file_path):
      raise FileNotFoundError(f"File to send does not exist: '{file_path}'.")

    file_size = os.path.getsize(file_path)
    if file_size > self.MAX_FILE_SIZE_BYTES:
      size_mb = file_size / (1024 * 1024)
      raise ValueError(
        f"File '{file_path}' is {size_mb:.2f} MB, exceeding Telegram Bot API's 50 MB upload limit."
      )

    url = f"{self.TELEGRAM_API_BASE_URL}/bot{self.bot_key}/sendDocument"
    filename = os.path.basename(file_path)
    data: dict[str, str] = {"chat_id": target_chat_id}
    if caption:
      data["caption"] = str(caption)

    self._log_info(
      f"Sending '{filename}' ({file_size / (1024 * 1024):.2f} MB) via Telegram bot '{self.bot_name}' to chat '{target_chat_id}' ..."
    )

    with open(file_path, "rb") as file_obj:
      response = requests.post(
        url,
        data=data,
        files={"document": (filename, file_obj)},
        timeout=self.timeout_sec,
      )

    return self._parse_response(response, "sendDocument")
