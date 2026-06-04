"""Сбор метрик системы (Arch Linux) через psutil + чтение состояний."""
from __future__ import annotations

import shutil
import socket
from dataclasses import dataclass

import psutil


@dataclass
class Snapshot:
    cpu: float          # %
    ram: float          # %
    ram_used_gb: float
    ram_total_gb: float
    swap: float         # %
    disk: float         # % (корень /)
    disk_used_gb: float
    disk_total_gb: float
    temp: float | None  # °C, максимальная по датчикам
    uptime_h: float
    load1: float
    load5: float
    load15: float
    net_sent_mb: float
    net_recv_mb: float


def _max_temp() -> float | None:
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, NotImplementedError):
        return None
    best: float | None = None
    for entries in temps.values():
        for e in entries:
            if e.current and (best is None or e.current > best):
                best = e.current
    return best


def take_snapshot() -> Snapshot:
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    du = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    try:
        load1, load5, load15 = psutil.getloadavg()
    except (AttributeError, OSError):
        load1 = load5 = load15 = 0.0
    uptime = (psutil.time.time() - psutil.boot_time()) / 3600.0

    return Snapshot(
        cpu=psutil.cpu_percent(interval=0.5),
        ram=vm.percent,
        ram_used_gb=vm.used / 1024 ** 3,
        ram_total_gb=vm.total / 1024 ** 3,
        swap=sw.percent,
        disk=du.percent,
        disk_used_gb=du.used / 1024 ** 3,
        disk_total_gb=du.total / 1024 ** 3,
        temp=_max_temp(),
        uptime_h=uptime,
        load1=load1,
        load5=load5,
        load15=load15,
        net_sent_mb=net.bytes_sent / 1024 ** 2,
        net_recv_mb=net.bytes_recv / 1024 ** 2,
    )


def _bar(percent: float, width: int = 10) -> str:
    filled = int(round(percent / 100 * width))
    filled = max(0, min(width, filled))
    return "█" * filled + "░" * (width - filled)


def format_status(s: Snapshot) -> str:
    temp = f"{s.temp:.0f}°C" if s.temp is not None else "n/a"
    lines = [
        "*🟢 СОСТОЯНИЕ ЦИКЛОПА*",
        "",
        f"⚙️ CPU   `{_bar(s.cpu)}` {s.cpu:.0f}%",
        f"🧠 RAM   `{_bar(s.ram)}` {s.ram:.0f}%  ({s.ram_used_gb:.1f}/{s.ram_total_gb:.1f} GB)",
        f"💾 Диск  `{_bar(s.disk)}` {s.disk:.0f}%  ({s.disk_used_gb:.0f}/{s.disk_total_gb:.0f} GB)",
        f"🌡 Темп.  {temp}",
        f"♻️ Swap   {s.swap:.0f}%",
        "",
        f"📈 Load: {s.load1:.2f} / {s.load5:.2f} / {s.load15:.2f}",
        f"🌐 Сеть: ↑{s.net_sent_mb:.0f} MB  ↓{s.net_recv_mb:.0f} MB",
        f"⏱ Аптайм: {s.uptime_h:.1f} ч",
    ]
    return "\n".join(lines)


def top_processes(n: int = 5) -> str:
    procs = []
    for p in psutil.process_iter(["name", "cpu_percent", "memory_percent"]):
        try:
            procs.append(p.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    procs.sort(key=lambda x: (x.get("cpu_percent") or 0), reverse=True)
    lines = ["*🔥 Топ процессов по CPU:*", ""]
    for p in procs[:n]:
        name = (p.get("name") or "?")[:20]
        cpu = p.get("cpu_percent") or 0
        mem = p.get("memory_percent") or 0
        lines.append(f"`{name:<20}` CPU {cpu:>5.1f}%  MEM {mem:>4.1f}%")
    return "\n".join(lines)


def check_port(port: int, host: str = "127.0.0.1", timeout: float = 1.0) -> bool:
    """True если порт слушается (локалхост доступен)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def listening_ports() -> list[tuple[int, str, int]]:
    """Список (порт, имя процесса, pid) для слушающих TCP-сокетов."""
    out: list[tuple[int, str, int]] = []
    seen = set()
    for conn in psutil.net_connections(kind="tcp"):
        if conn.status != psutil.CONN_LISTEN or not conn.laddr:
            continue
        port = conn.laddr.port
        if port in seen:
            continue
        seen.add(port)
        name = "?"
        if conn.pid:
            try:
                name = psutil.Process(conn.pid).name()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        out.append((port, name, conn.pid or 0))
    out.sort(key=lambda x: x[0])
    return out


def has_systemctl() -> bool:
    return shutil.which("systemctl") is not None


def has_docker() -> bool:
    return shutil.which("docker") is not None
