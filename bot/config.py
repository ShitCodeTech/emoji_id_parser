from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(slots=True)
class Config:
    bot_token: str
    admin_ids: set[int]
    db_path: str
    require_channel: bool
    required_channel: str


def _parse_admin_ids(value: str | None) -> set[int]:
    if not value:
        return set()

    result: set[int] = set()
    for raw in value.split(","):
        raw = raw.strip()
        if not raw:
            continue
        try:
            result.add(int(raw))
        except ValueError as exc:
            raise ValueError(f"Invalid ADMIN_IDS value: {raw!r}") from exc
    return result


def _parse_bool(value: str | None, *, default: bool = False) -> bool:
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def load_config() -> Config:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN is required")

    admin_ids = _parse_admin_ids(os.getenv("ADMIN_IDS"))
    db_path = os.getenv("DB_PATH", "data/bot.db").strip() or "data/bot.db"
    require_channel = _parse_bool(os.getenv("REQUIRE_CHANNEL"), default=False)
    required_channel = os.getenv("REQUIRED_CHANNEL", "@try2hidevpn").strip()

    if require_channel and not required_channel:
        raise RuntimeError("REQUIRED_CHANNEL is required when REQUIRE_CHANNEL=true")

    return Config(
        bot_token=token,
        admin_ids=admin_ids,
        db_path=db_path,
        require_channel=require_channel,
        required_channel=required_channel,
    )
