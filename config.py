"""Конфигурация Cyclops Bot. Читается из переменных окружения / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _ids(value: str) -> list[int]:
    out = []
    for part in value.split(","):
        part = part.strip()
        if part.isdigit():
            out.append(int(part))
    return out


def _items(value: str) -> list[str]:
    return [p.strip() for p in value.split(",") if p.strip()]


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Thresholds:
    cpu_warn: int = _int("CPU_WARN", 85)
    cpu_crit: int = _int("CPU_CRIT", 95)
    ram_warn: int = _int("RAM_WARN", 85)
    ram_crit: int = _int("RAM_CRIT", 95)
    disk_warn: int = _int("DISK_WARN", 85)
    disk_crit: int = _int("DISK_CRIT", 95)
    temp_warn: int = _int("TEMP_WARN", 75)
    temp_crit: int = _int("TEMP_CRIT", 90)


@dataclass(frozen=True)
class Config:
    token: str = os.getenv("BOT_TOKEN", "")
    allowed_users: list[int] = field(default_factory=lambda: _ids(os.getenv("ALLOWED_USERS", "")))
    monitor_interval: int = _int("MONITOR_INTERVAL", 30)
    watch_services: list[str] = field(default_factory=lambda: _items(os.getenv("WATCH_SERVICES", "")))
    watch_ports: list[str] = field(default_factory=lambda: _items(os.getenv("WATCH_PORTS", "")))
    thresholds: Thresholds = field(default_factory=Thresholds)

    def validate(self) -> None:
        if not self.token:
            raise SystemExit("Не задан BOT_TOKEN (см. .env.example)")
        if not self.allowed_users:
            raise SystemExit("Не задан ALLOWED_USERS — бот не пустит никого (см. .env.example)")


CONFIG = Config()
