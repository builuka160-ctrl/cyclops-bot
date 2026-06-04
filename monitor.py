"""Сбор метрик системы через psutil и системные вызовы."""
from __future__ import annotations

import shutil
import socket
import subprocess
import time
from dataclasses import dataclass, field

import psutil


# ---------------------------------------------------------------------------
# Dataclass снапшота
# ---------------------------------------------------------------------------

@dataclass
class Snapshot:
    # CPU
    cpu: float                              # общая загрузка %
    per_cpu: list[float]                    # загрузка по ядрам
    cpu_freq_mhz: float | None              # текущая частота
    cpu_freq_max_mhz: float | None
    cpu_cores_physical: int
    cpu_cores_logical: int
    # RAM
    ram: float
    ram_used_gb: float
    ram_total_gb: float
    ram_available_gb: float
    ram_cached_gb: float
    ram_buffers_gb: float
    # Swap
    swap: float
    swap_used_gb: float
    swap_total_gb: float
    # Disk
    disk: float                             # % корня /
    disk_used_gb: float
    disk_total_gb: float
    disk_read_mb: float                     # суммарно с загрузки ОС
    disk_write_mb: float
    all_partitions: list[tuple[str, float, float, float]]  # (mount, used_gb, total_gb, %)
    # Температура
    temp: float | None                      # максимум по всем датчикам
    per_temp: dict[str, float]              # sensor_name -> max_temp
    # Нагрузка / аптайм
    uptime_h: float
    load1: float
    load5: float
    load15: float
    # Сеть
    net_sent_mb: float
    net_recv_mb: float
    net_interfaces: dict[str, tuple[float, float]]  # iface -> (sent_mb, recv_mb)
    # Батарея
    battery: float | None
    battery_charging: bool
    # GPU (nvidia-smi, если есть)
    gpu_load: float | None
    gpu_temp: float | None
    gpu_mem_used_mb: float | None
    gpu_mem_total_mb: float | None
    # Система
    hostname: str
    kernel: str
    process_count: int
    thread_count: int
    timestamp: float = field(default_factory=time.time)


# ---------------------------------------------------------------------------
# Вспомогательные сборщики
# ---------------------------------------------------------------------------

def _max_temp() -> tuple[float | None, dict[str, float]]:
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, NotImplementedError):
        return None, {}
    best: float | None = None
    per: dict[str, float] = {}
    for sensor_name, entries in temps.items():
        vals = [e.current for e in entries if e.current]
        if not vals:
            continue
        mx = max(vals)
        per[sensor_name] = mx
        if best is None or mx > best:
            best = mx
    return best, per


def _gpu_stats() -> tuple[float | None, float | None, float | None, float | None]:
    """Возвращает (load%, temp°C, mem_used_mb, mem_total_mb) через nvidia-smi."""
    if not shutil.which("nvidia-smi"):
        return None, None, None, None
    try:
        r = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True, text=True, timeout=5,
        )
        if r.returncode != 0 or not r.stdout.strip():
            return None, None, None, None
        parts = [p.strip() for p in r.stdout.strip().splitlines()[0].split(",")]
        if len(parts) < 4:
            return None, None, None, None
        return float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3])
    except Exception:
        return None, None, None, None


def _kernel_version() -> str:
    try:
        r = subprocess.run(["uname", "-r"], capture_output=True, text=True, timeout=3)
        return r.stdout.strip()
    except Exception:
        return "unknown"


def _all_partitions() -> list[tuple[str, float, float, float]]:
    skip_fs = {"squashfs", "tmpfs", "devtmpfs", "overlay", "proc", "sysfs", "cgroup"}
    result = []
    seen = set()
    for part in psutil.disk_partitions(all=False):
        if not part.mountpoint or part.fstype in skip_fs:
            continue
        if part.mountpoint in seen:
            continue
        seen.add(part.mountpoint)
        try:
            u = psutil.disk_usage(part.mountpoint)
            result.append((part.mountpoint, u.used / 1024 ** 3, u.total / 1024 ** 3, u.percent))
        except (PermissionError, OSError):
            continue
    result.sort(key=lambda x: x[0])
    return result


# ---------------------------------------------------------------------------
# Основной снапшот
# ---------------------------------------------------------------------------

def take_snapshot() -> Snapshot:
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()
    du = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    net_per = psutil.net_io_counters(pernic=True)

    try:
        dio = psutil.disk_io_counters()
        disk_read_mb = (dio.read_bytes / 1024 ** 2) if dio else 0.0
        disk_write_mb = (dio.write_bytes / 1024 ** 2) if dio else 0.0
    except Exception:
        disk_read_mb = disk_write_mb = 0.0

    try:
        load1, load5, load15 = psutil.getloadavg()
    except (AttributeError, OSError):
        load1 = load5 = load15 = 0.0

    temp, per_temp = _max_temp()
    gpu_load, gpu_temp, gpu_mem_used, gpu_mem_total = _gpu_stats()

    battery: float | None = None
    battery_charging = False
    try:
        bat = psutil.sensors_battery()
        if bat is not None:
            battery = bat.percent
            battery_charging = bool(bat.power_plugged)
    except (AttributeError, NotImplementedError):
        pass

    net_interfaces: dict[str, tuple[float, float]] = {
        iface: (c.bytes_sent / 1024 ** 2, c.bytes_recv / 1024 ** 2)
        for iface, c in net_per.items()
        if iface != "lo"
    }

    try:
        freq = psutil.cpu_freq()
        cpu_freq_mhz = freq.current if freq else None
        cpu_freq_max_mhz = freq.max if freq else None
    except Exception:
        cpu_freq_mhz = cpu_freq_max_mhz = None

    per_cpu = psutil.cpu_percent(interval=0.5, percpu=True)
    cpu_total = sum(per_cpu) / len(per_cpu) if per_cpu else 0.0

    thread_count = 0
    proc_count = 0
    try:
        for p in psutil.process_iter(["num_threads"]):
            proc_count += 1
            thread_count += p.info.get("num_threads") or 0
    except Exception:
        proc_count = len(psutil.pids())

    return Snapshot(
        cpu=cpu_total,
        per_cpu=per_cpu,
        cpu_freq_mhz=cpu_freq_mhz,
        cpu_freq_max_mhz=cpu_freq_max_mhz,
        cpu_cores_physical=psutil.cpu_count(logical=False) or 0,
        cpu_cores_logical=psutil.cpu_count(logical=True) or 0,
        ram=vm.percent,
        ram_used_gb=vm.used / 1024 ** 3,
        ram_total_gb=vm.total / 1024 ** 3,
        ram_available_gb=vm.available / 1024 ** 3,
        ram_cached_gb=getattr(vm, "cached", 0) / 1024 ** 3,
        ram_buffers_gb=getattr(vm, "buffers", 0) / 1024 ** 3,
        swap=sw.percent,
        swap_used_gb=sw.used / 1024 ** 3,
        swap_total_gb=sw.total / 1024 ** 3,
        disk=du.percent,
        disk_used_gb=du.used / 1024 ** 3,
        disk_total_gb=du.total / 1024 ** 3,
        disk_read_mb=disk_read_mb,
        disk_write_mb=disk_write_mb,
        all_partitions=_all_partitions(),
        temp=temp,
        per_temp=per_temp,
        uptime_h=(time.time() - psutil.boot_time()) / 3600.0,
        load1=load1,
        load5=load5,
        load15=load15,
        net_sent_mb=net.bytes_sent / 1024 ** 2,
        net_recv_mb=net.bytes_recv / 1024 ** 2,
        net_interfaces=net_interfaces,
        battery=battery,
        battery_charging=battery_charging,
        gpu_load=gpu_load,
        gpu_temp=gpu_temp,
        gpu_mem_used_mb=gpu_mem_used,
        gpu_mem_total_mb=gpu_mem_total,
        hostname=socket.gethostname(),
        kernel=_kernel_version(),
        process_count=proc_count,
        thread_count=thread_count,
    )


# ---------------------------------------------------------------------------
# Форматирование
# ---------------------------------------------------------------------------

def _bar(percent: float, width: int = 10) -> str:
    filled = max(0, min(width, int(round(percent / 100 * width))))
    return "█" * filled + "░" * (width - filled)


def _level_icon(pct: float, warn: float = 80, crit: float = 90) -> str:
    if pct >= crit:
        return "🔴"
    if pct >= warn:
        return "🟡"
    return "🟢"


def format_status(s: Snapshot) -> str:
    temp_str = f"{s.temp:.0f}°C" if s.temp is not None else "n/a"
    gpu_str = (
        f"  |  🎮 GPU {s.gpu_load:.0f}% / {s.gpu_temp:.0f}°C"
        if s.gpu_load is not None else ""
    )
    bat_line = ""
    if s.battery is not None:
        icon = "🔌" if s.battery_charging else "🔋"
        bat_line = f"\n{icon} Батарея  `{_bar(s.battery)}` {s.battery:.0f}%"

    lines = [
        f"*🖥 {s.hostname}*  _ядро {s.kernel}_",
        f"_Аптайм: {s.uptime_h:.1f} ч  |  Процессов: {s.process_count}_",
        "",
        f"{_level_icon(s.cpu)} CPU   `{_bar(s.cpu)}` {s.cpu:.0f}%{gpu_str}",
        f"{_level_icon(s.ram)} RAM   `{_bar(s.ram)}` {s.ram:.0f}%"
        f"  ({s.ram_used_gb:.1f}/{s.ram_total_gb:.1f} GB)",
        f"{_level_icon(s.disk)} Диск  `{_bar(s.disk)}` {s.disk:.0f}%"
        f"  ({s.disk_used_gb:.0f}/{s.disk_total_gb:.0f} GB)",
        f"🌡 Темп.  {temp_str}  |  ♻️ Swap {s.swap:.0f}%",
    ]
    if bat_line:
        lines.append(bat_line)
    lines += [
        "",
        f"📈 Load: `{s.load1:.2f}` / `{s.load5:.2f}` / `{s.load15:.2f}`",
        f"🌐 Сеть: ↑{s.net_sent_mb:.0f} MB  ↓{s.net_recv_mb:.0f} MB",
    ]
    return "\n".join(lines)


def format_cpu(s: Snapshot) -> str:
    freq_str = ""
    if s.cpu_freq_mhz:
        max_str = f" / {s.cpu_freq_max_mhz:.0f}" if s.cpu_freq_max_mhz else ""
        freq_str = f"\nЧастота: `{s.cpu_freq_mhz:.0f}{max_str} MHz`"

    lines = [
        "*⚙️ Детально: CPU*",
        "",
        f"Загрузка:  `{_bar(s.cpu, 14)}` {s.cpu:.1f}%",
        f"Ядра:      {s.cpu_cores_physical} физ. / {s.cpu_cores_logical} лог.",
    ]
    if freq_str:
        lines.append(freq_str.lstrip("\n"))
    lines.append("")

    for i, pct in enumerate(s.per_cpu[:16]):
        icon = _level_icon(pct, 80, 95)
        lines.append(f"{icon} Core {i:<2}  `{_bar(pct, 12)}` {pct:>5.1f}%")

    if len(s.per_cpu) > 16:
        lines.append(f"_… и ещё {len(s.per_cpu) - 16} ядер_")

    lines += [
        "",
        f"Load avg: `{s.load1:.2f}` / `{s.load5:.2f}` / `{s.load15:.2f}`  (1/5/15 мин)",
        f"Аптайм: {s.uptime_h:.1f} ч  |  Потоков: {s.thread_count}",
    ]
    return "\n".join(lines)


def format_memory(s: Snapshot) -> str:
    lines = [
        "*🧠 Детально: Память*",
        "",
        f"Занято:     `{_bar(s.ram, 12)}` {s.ram:.1f}%",
        f"            {s.ram_used_gb:.2f} / {s.ram_total_gb:.2f} GB",
        f"Доступно:   {s.ram_available_gb:.2f} GB",
    ]
    if s.ram_cached_gb > 0.01:
        lines.append(f"Кэш:        {s.ram_cached_gb:.2f} GB")
    if s.ram_buffers_gb > 0.01:
        lines.append(f"Буферы:     {s.ram_buffers_gb:.2f} GB")
    lines += [
        "",
        f"*♻️ Swap:*   `{_bar(s.swap, 12)}` {s.swap:.1f}%",
        f"            {s.swap_used_gb:.2f} / {s.swap_total_gb:.2f} GB",
    ]
    return "\n".join(lines)


def format_disk(s: Snapshot) -> str:
    lines = ["*💾 Детально: Диски*", ""]
    partitions = s.all_partitions or [("/", s.disk_used_gb, s.disk_total_gb, s.disk)]
    for mount, used, total, pct in partitions:
        icon = _level_icon(pct, 80, 90)
        lines.append(f"{icon} `{mount:<14}` `{_bar(pct, 10)}` {pct:.0f}%")
        lines.append(f"   {used:.1f} / {total:.1f} GB")
    lines += [
        "",
        f"I/O (с запуска ОС):",
        f"  Прочитано: `{s.disk_read_mb / 1024:.2f} GB`",
        f"  Записано:  `{s.disk_write_mb / 1024:.2f} GB`",
    ]
    return "\n".join(lines)


def format_network(s: Snapshot) -> str:
    lines = ["*🌐 Детально: Сеть*", ""]
    if s.net_interfaces:
        for iface, (sent, recv) in sorted(s.net_interfaces.items()):
            lines.append(f"`{iface:<14}` ↑{sent:.1f} MB  ↓{recv:.1f} MB")
    else:
        lines.append(f"Всего: ↑{s.net_sent_mb:.1f} MB  ↓{s.net_recv_mb:.1f} MB")
    return "\n".join(lines)


def format_temps(s: Snapshot) -> str:
    if not s.per_temp:
        return "🌡 Температурные датчики не обнаружены.\n_Установи `lm_sensors` и запусти `sensors-detect`._"
    lines = ["*🌡 Температурные датчики*", ""]
    for sensor, t in sorted(s.per_temp.items(), key=lambda x: -x[1]):
        icon = "🔴" if t >= 85 else ("🟡" if t >= 70 else "🟢")
        lines.append(f"{icon} `{sensor:<22}` {t:.0f}°C")
    if s.temp is not None:
        lines.append(f"\nМаксимум по всем датчикам: *{s.temp:.0f}°C*")
    return "\n".join(lines)


def format_gpu(s: Snapshot) -> str:
    if s.gpu_load is None:
        return "🎮 GPU не обнаружен или `nvidia-smi` недоступен."
    lines = [
        "*🎮 Детально: GPU*",
        "",
        f"Загрузка: `{_bar(s.gpu_load)}` {s.gpu_load:.0f}%",
    ]
    if s.gpu_temp is not None:
        lines.append(f"Темп.:    `{s.gpu_temp:.0f}°C`")
    if s.gpu_mem_used_mb is not None and s.gpu_mem_total_mb:
        pct = s.gpu_mem_used_mb / s.gpu_mem_total_mb * 100
        lines.append(
            f"VRAM:     `{_bar(pct)}` {pct:.0f}%"
            f"  ({s.gpu_mem_used_mb:.0f} / {s.gpu_mem_total_mb:.0f} MB)"
        )
    return "\n".join(lines)


def format_battery(s: Snapshot) -> str:
    if s.battery is None:
        return "🔋 Батарея не обнаружена.\n_Это нормально для десктопа._"
    icon = "🔌" if s.battery_charging else "🔋"
    status = "заряжается" if s.battery_charging else "разряжается"
    warn = ""
    if not s.battery_charging and s.battery < 20:
        warn = "\n⚠️ _Заряд критически низкий!_"
    return (
        f"*{icon} Батарея*\n\n"
        f"Заряд:  `{_bar(s.battery)}` {s.battery:.0f}%\n"
        f"Статус: {status}{warn}"
    )


# ---------------------------------------------------------------------------
# Процессы
# ---------------------------------------------------------------------------

def get_processes(n: int = 50) -> list[dict]:
    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "status"]):
        try:
            procs.append(p.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    procs.sort(key=lambda x: (x.get("cpu_percent") or 0), reverse=True)
    return procs[:n]


def format_processes_page(procs: list[dict], page: int = 0, page_size: int = 10) -> str:
    start = page * page_size
    chunk = procs[start: start + page_size]
    total_pages = max(1, -(-len(procs) // page_size))
    lines = [f"*🔥 Процессы по CPU (стр. {page + 1}/{total_pages}):*", ""]
    for p in chunk:
        pid = p.get("pid") or 0
        name = (p.get("name") or "?")[:18]
        cpu = p.get("cpu_percent") or 0.0
        mem = p.get("memory_percent") or 0.0
        lines.append(f"`{pid:>6}` `{name:<18}` CPU {cpu:>5.1f}%  MEM {mem:>4.1f}%")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Порты
# ---------------------------------------------------------------------------

def check_port(port: int, host: str = "127.0.0.1", timeout: float = 1.0) -> bool:
    import socket as _s
    with _s.socket(_s.AF_INET, _s.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def listening_ports() -> list[tuple[int, str, int]]:
    out: list[tuple[int, str, int]] = []
    seen: set[int] = set()
    try:
        conns = psutil.net_connections(kind="tcp")
    except (psutil.AccessDenied, PermissionError):
        return []
    for conn in conns:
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


# ---------------------------------------------------------------------------
# Утилиты
# ---------------------------------------------------------------------------

def has_systemctl() -> bool:
    return shutil.which("systemctl") is not None


def has_docker() -> bool:
    return shutil.which("docker") is not None


def has_pacman() -> bool:
    return shutil.which("pacman") is not None
