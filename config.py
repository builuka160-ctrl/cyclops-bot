"""Конфигурация Alan Bot. Читается из переменных окружения / .env."""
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


def _bool(name: str, default: bool) -> bool:
    val = os.getenv(name, "").lower()
    if val in ("1", "true", "yes", "on"):
        return True
    if val in ("0", "false", "no", "off"):
        return False
    return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Thresholds:
    cpu_warn: int = _int("CPU_WARN", 85)
    cpu_crit: int = _int("CPU_CRIT", 95)
    ram_warn: int = _int("RAM_WARN", 85)
    ram_crit: int = _int("RAM_CRIT", 95)
    swap_warn: int = _int("SWAP_WARN", 60)
    swap_crit: int = _int("SWAP_CRIT", 85)
    disk_warn: int = _int("DISK_WARN", 85)
    disk_crit: int = _int("DISK_CRIT", 95)
    temp_warn: int = _int("TEMP_WARN", 75)
    temp_crit: int = _int("TEMP_CRIT", 90)
    load_warn: float = _float("LOAD_WARN", 3.0)
    load_crit: float = _float("LOAD_CRIT", 6.0)


@dataclass(frozen=True)
class Config:
    token: str = os.getenv("BOT_TOKEN", "")
    allowed_users: list[int] = field(
        default_factory=lambda: _ids(os.getenv("ALLOWED_USERS", ""))
    )
    # Имя владельца — Алан обращается к нему по имени
    user_name: str = os.getenv("USER_NAME", "Лука")
    monitor_interval: int = _int("MONITOR_INTERVAL", 30)
    watch_services: list[str] = field(
        default_factory=lambda: _items(os.getenv("WATCH_SERVICES", ""))
    )
    watch_ports: list[str] = field(
        default_factory=lambda: _items(os.getenv("WATCH_PORTS", ""))
    )
    ping_hosts: list[str] = field(
        default_factory=lambda: _items(os.getenv("PING_HOSTS", "8.8.8.8,1.1.1.1"))
    )
    alert_history_size: int = _int("ALERT_HISTORY_SIZE", 50)
    # Разрешить /reboot и /shutdown (по умолчанию запрещено)
    reboot_allowed: bool = _bool("REBOOT_ALLOWED", False)
    shutdown_allowed: bool = _bool("SHUTDOWN_ALLOWED", False)
    # Проверять обновления через pacman / checkupdates
    pacman_check: bool = _bool("PACMAN_CHECK", True)
    # Сколько процессов показывать в /proc (пагинация по 10)
    top_processes: int = _int("TOP_PROCESSES", 50)
    thresholds: Thresholds = field(default_factory=Thresholds)

    def validate(self) -> None:
        if not self.token:
            raise SystemExit("Не задан BOT_TOKEN (см. .env.example)")
        if not self.allowed_users:
            raise SystemExit("Не задан ALLOWED_USERS (см. .env.example)")


CONFIG = Config()
