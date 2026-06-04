"""Управление сервисами, процессами и системными командами.

Все внешние команды запускаются без shell=True. Имена юнитов и контейнеров
валидируются перед передачей в subprocess.
"""
from __future__ import annotations

import asyncio
import re
import shutil

import psutil

# Разрешённые действия
SYSTEMD_ACTIONS = {"start", "stop", "restart", "status", "is-active", "enable", "disable"}
DOCKER_ACTIONS = {"start", "stop", "restart", "logs"}

# Допустимые символы в именах юнитов и контейнеров
_NAME_RE = re.compile(r"^[A-Za-z0-9._@:/\-]+$")
# Допустимые хосты для пинга (IP и hostname)
_HOST_RE = re.compile(r"^[A-Za-z0-9.\-]+$")


def valid_name(name: str) -> bool:
    return bool(name) and len(name) <= 128 and _NAME_RE.match(name) is not None


def valid_host(host: str) -> bool:
    return bool(host) and len(host) <= 253 and _HOST_RE.match(host) is not None


# ---------------------------------------------------------------------------
# Базовый runner
# ---------------------------------------------------------------------------

async def _run(*args: str, timeout: float = 20.0) -> tuple[int, str]:
    """Запустить команду без shell, вернуть (returncode, вывод)."""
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


# ---------------------------------------------------------------------------
# systemd
# ---------------------------------------------------------------------------

async def systemctl(action: str, unit: str) -> tuple[bool, str]:
    if action not in SYSTEMD_ACTIONS:
        return False, f"Недопустимое действие: {action}"
    if not valid_name(unit):
        return False, f"Недопустимое имя юнита: {unit}"
    if action in {"status", "is-active"}:
        cmd = ["systemctl", action, unit, "--no-pager"]
    else:
        cmd = ["sudo", "-n", "systemctl", action, unit]
    code, out = await _run(*cmd)
    return code == 0, out or "(нет вывода)"


async def service_active(unit: str) -> bool:
    _, out = await _run("systemctl", "is-active", unit)
    return out.strip() == "active"


async def list_watched_services(units: list[str]) -> str:
    if not units:
        return "Список наблюдаемых сервисов пуст.\n_Добавь WATCH\\_SERVICES в .env_"
    lines = ["*🛠 Сервисы (systemd):*", ""]
    for u in units:
        active = await service_active(u)
        mark = "🟢" if active else "🔴"
        state = "active" if active else "down"
        lines.append(f"{mark} `{u}` — {state}")
    return "\n".join(lines)


async def journalctl_tail(unit: str, lines: int = 20) -> str:
    """Последние N строк лога. unit='_kernel' → системный журнал."""
    lines = max(5, min(lines, 100))
    if unit == "_kernel":
        cmd = ["journalctl", "-n", str(lines), "--no-pager", "-o", "short"]
    else:
        if not valid_name(unit):
            return "Недопустимое имя юнита."
        cmd = ["journalctl", "-u", unit, "-n", str(lines), "--no-pager", "-o", "short"]
    code, out = await _run(*cmd, timeout=15.0)
    if code != 0:
        return f"❌ journalctl недоступен:\n{out}"
    if not out:
        return "Журнал пуст."
    # Обрезаем до лимита Telegram
    if len(out) > 3500:
        out = "…(обрезано)\n" + out[-3400:]
    return f"```\n{out}\n```"


# ---------------------------------------------------------------------------
# Docker
# ---------------------------------------------------------------------------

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
        status_str = parts[2] if len(parts) > 2 else ""
        mark = "🟢" if state == "running" else "🔴"
        lines.append(f"{mark} `{name}` — {state}  _{status_str}_")
    return "\n".join(lines)


async def docker_action(action: str, name: str) -> tuple[bool, str]:
    if action not in DOCKER_ACTIONS:
        return False, f"Недопустимое действие: {action}"
    if not valid_name(name):
        return False, f"Недопустимое имя контейнера: {name}"
    code, out = await _run("docker", action, name)
    return code == 0, out or f"{action} {name}: выполнено."


async def docker_logs(name: str, tail: int = 30) -> str:
    if not valid_name(name):
        return "Недопустимое имя контейнера."
    code, out = await _run("docker", "logs", "--tail", str(tail), name)
    if code != 0:
        return f"❌ Не удалось получить логи {name}:\n{out}"
    if not out:
        return f"Логи контейнера `{name}` пусты."
    if len(out) > 3500:
        out = "…(обрезано)\n" + out[-3400:]
    return f"*📜 Логи `{name}` (tail {tail}):*\n```\n{out}\n```"


async def docker_names() -> list[str]:
    code, out = await _run("docker", "ps", "-a", "--format", "{{.Names}}")
    if code != 0 or not out:
        return []
    return out.splitlines()


# ---------------------------------------------------------------------------
# Процессы
# ---------------------------------------------------------------------------

async def kill_process(pid: int) -> tuple[bool, str]:
    """Отправить SIGTERM процессу по PID."""
    try:
        p = psutil.Process(pid)
        name = p.name()
        p.terminate()
        return True, f"Сигнал SIGTERM отправлен `{name}` (PID {pid})."
    except psutil.NoSuchProcess:
        return False, f"Процесс PID {pid} уже не существует."
    except psutil.AccessDenied:
        return False, f"Нет прав для завершения PID {pid}."
    except Exception as e:  # noqa: BLE001
        return False, f"Ошибка: {e}"


def process_info(pid: int) -> str | None:
    """Возвращает краткое описание процесса или None если не найден."""
    try:
        p = psutil.Process(pid)
        with p.oneshot():
            name = p.name()
            cpu = p.cpu_percent(interval=0.1)
            mem = p.memory_percent()
            status = p.status()
            try:
                cmdline = " ".join(p.cmdline())[:120]
            except (psutil.AccessDenied, psutil.ZombieProcess):
                cmdline = "(недоступно)"
        return (
            f"*PID {pid}* — `{name}`\n"
            f"CPU: {cpu:.1f}%  MEM: {mem:.1f}%  Статус: {status}\n"
            f"Cmd: `{cmdline}`"
        )
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


# ---------------------------------------------------------------------------
# Сеть
# ---------------------------------------------------------------------------

async def ping_host(host: str, count: int = 4) -> tuple[bool, str]:
    if not valid_host(host):
        return False, f"Недопустимый хост: {host}"
    code, out = await _run("ping", "-c", str(count), "-W", "2", host, timeout=15.0)
    if code == 0:
        # Извлечь строку статистики
        for line in reversed(out.splitlines()):
            if "min/avg/max" in line or "rtt" in line or "round-trip" in line:
                return True, f"✅ `{host}` доступен\n```\n{line}\n```"
        return True, f"✅ `{host}` доступен"
    return False, f"❌ `{host}` недоступен\n```\n{out[-300:]}\n```"


# ---------------------------------------------------------------------------
# Обновления (pacman)
# ---------------------------------------------------------------------------

async def pacman_check_updates() -> str:
    """Проверить доступные обновления. Использует checkupdates (pacman-contrib)."""
    if shutil.which("checkupdates"):
        code, out = await _run("checkupdates", timeout=60.0)
        # checkupdates возвращает 0 если есть обновления, 2 если нет
        if code == 2 or (code == 0 and not out):
            return "✅ Система актуальна. Обновлений нет."
        if code == 0 and out:
            count = len(out.splitlines())
            preview = out[:2000]
            if len(out) > 2000:
                preview += f"\n…и ещё {len(out.splitlines()) - len(preview.splitlines())} пакетов"
            return f"📦 Доступно обновлений: *{count}*\n\n```\n{preview}\n```"
        return f"⚠️ checkupdates вернул код {code}:\n{out[:500]}"
    elif shutil.which("pacman"):
        # pacman -Qu требует sudo или работы в пространстве без блокировок
        code, out = await _run("pacman", "-Qu", "--noconfirm", timeout=30.0)
        if code == 0 and out:
            count = len(out.splitlines())
            return f"📦 Доступно обновлений: *{count}*\n\n```\n{out[:2000]}\n```"
        if code == 0 and not out:
            return "✅ Система актуальна. Обновлений нет."
        return f"⚠️ Не удалось проверить обновления (код {code}):\n{out[:300]}"
    return "❌ `pacman` не найден. Это не Arch Linux?"


# ---------------------------------------------------------------------------
# Пользователи в системе
# ---------------------------------------------------------------------------

async def who_logged_in() -> str:
    code, out = await _run("who")
    if code != 0 or not out:
        # Попробуем w
        code2, out2 = await _run("w", "-h")
        if code2 == 0 and out2:
            return f"*👥 Активные сессии:*\n```\n{out2[:2000]}\n```"
        return "👥 Активных сессий не обнаружено."
    return f"*👥 Активные сессии:*\n```\n{out[:2000]}\n```"


# ---------------------------------------------------------------------------
# Управление питанием
# ---------------------------------------------------------------------------

async def system_reboot() -> tuple[bool, str]:
    code, out = await _run("sudo", "-n", "systemctl", "reboot")
    return code == 0, out or "Команда перезагрузки отправлена."


async def system_shutdown() -> tuple[bool, str]:
    code, out = await _run("sudo", "-n", "systemctl", "poweroff")
    return code == 0, out or "Команда выключения отправлена."
