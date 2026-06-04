"""Управление сервисами: systemd, docker, локальные порты.

Все вызовы внешних команд асинхронные и с таймаутом. Имена юнитов/контейнеров
валидируются, чтобы исключить инъекции в shell (запускаем без shell=True).
"""
from __future__ import annotations

import asyncio
import re

# systemctl действия, разрешённые боту
SYSTEMD_ACTIONS = {"start", "stop", "restart", "status", "is-active"}
DOCKER_ACTIONS = {"start", "stop", "restart"}

# Разрешённые символы в имени юнита/контейнера
_NAME_RE = re.compile(r"^[A-Za-z0-9._@:-]+$")


def valid_name(name: str) -> bool:
    return bool(name) and len(name) <= 128 and _NAME_RE.match(name) is not None


async def _run(*args: str, timeout: float = 15.0) -> tuple[int, str]:
    """Запустить команду без shell, вернуть (returncode, объединённый вывод)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        return proc.returncode or 0, out.decode("utf-8", "replace").strip()
    except asyncio.TimeoutError:
        return 124, "⏱ Таймаут выполнения команды."
    except FileNotFoundError:
        return 127, "Команда не найдена (инструмент не установлен)."
    except Exception as e:  # noqa: BLE001
        return 1, f"Ошибка: {e}"


# ---------------- systemd ----------------

async def systemctl(action: str, unit: str) -> tuple[bool, str]:
    if action not in SYSTEMD_ACTIONS:
        return False, f"Недопустимое действие: {action}"
    if not valid_name(unit):
        return False, f"Недопустимое имя юнита: {unit}"
    # status/is-active — без root; start/stop/restart — через sudo (см. README)
    if action in {"status", "is-active"}:
        cmd = ["systemctl", action, unit, "--no-pager"]
    else:
        cmd = ["sudo", "-n", "systemctl", action, unit]
    code, out = await _run(*cmd)
    return code == 0, out or "(нет вывода)"


async def service_active(unit: str) -> bool:
    code, out = await _run("systemctl", "is-active", unit)
    return out.strip() == "active"


async def list_watched_services(units: list[str]) -> str:
    if not units:
        return "Список наблюдаемых сервисов пуст (WATCH_SERVICES в .env)."
    lines = ["*🛠 Сервисы (systemd):*", ""]
    for u in units:
        active = await service_active(u)
        mark = "🟢" if active else "🔴"
        lines.append(f"{mark} `{u}` — {'active' if active else 'down'}")
    return "\n".join(lines)


# ---------------- docker ----------------

async def docker_ps() -> str:
    code, out = await _run(
        "docker", "ps", "-a",
        "--format", "{{.Names}}\t{{.State}}\t{{.Status}}",
    )
    if code != 0:
        return f"❌ docker недоступен:\n{out}"
    if not out:
        return "Контейнеров нет."
    lines = ["*🐳 Docker контейнеры:*", ""]
    for row in out.splitlines():
        parts = row.split("\t")
        name = parts[0] if parts else "?"
        state = parts[1] if len(parts) > 1 else "?"
        mark = "🟢" if state == "running" else "🔴"
        lines.append(f"{mark} `{name}` — {state}")
    return "\n".join(lines)


async def docker_action(action: str, name: str) -> tuple[bool, str]:
    if action not in DOCKER_ACTIONS:
        return False, f"Недопустимое действие: {action}"
    if not valid_name(name):
        return False, f"Недопустимое имя контейнера: {name}"
    code, out = await _run("docker", action, name)
    return code == 0, out or f"Контейнер {name}: {action} выполнено."


async def docker_names() -> list[str]:
    code, out = await _run("docker", "ps", "-a", "--format", "{{.Names}}")
    if code != 0 or not out:
        return []
    return out.splitlines()
