"""Все клавиатуры Alan Bot — InlineKeyboardMarkup в одном месте."""
from __future__ import annotations

import math

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

PROC_PAGE_SIZE = 10


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📊 Статус", callback_data="status"),
            InlineKeyboardButton("🔥 Процессы", callback_data="top"),
        ],
        [
            InlineKeyboardButton("🖥 Подробнее", callback_data="detail_menu"),
            InlineKeyboardButton("🌡 Температуры", callback_data="temps"),
        ],
        [
            InlineKeyboardButton("🛠 Сервисы", callback_data="svc_menu"),
            InlineKeyboardButton("🐳 Docker", callback_data="dock_menu"),
        ],
        [
            InlineKeyboardButton("🌐 Локалхосты", callback_data="ports"),
            InlineKeyboardButton("🔌 Порты (listen)", callback_data="listen"),
        ],
        [
            InlineKeyboardButton("🌍 Пинг", callback_data="ping_menu"),
            InlineKeyboardButton("📦 Обновления", callback_data="updates"),
        ],
        [
            InlineKeyboardButton("📜 Журнал", callback_data="logs_menu"),
            InlineKeyboardButton("👥 Кто в сети", callback_data="who"),
        ],
        [
            InlineKeyboardButton("⚡ История тревог", callback_data="alert_history"),
            InlineKeyboardButton("🔄 Обновить", callback_data="status"),
        ],
    ])


def back_button(target: str = "menu") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⬅️ Назад", callback_data=target)]
    ])


def detail_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("⚙️ CPU по ядрам", callback_data="detail_cpu"),
            InlineKeyboardButton("🧠 Память", callback_data="detail_ram"),
        ],
        [
            InlineKeyboardButton("💾 Диски", callback_data="detail_disk"),
            InlineKeyboardButton("🌐 Сеть", callback_data="detail_net"),
        ],
        [
            InlineKeyboardButton("🎮 GPU", callback_data="detail_gpu"),
            InlineKeyboardButton("🔋 Батарея", callback_data="detail_battery"),
        ],
        [InlineKeyboardButton("⬅️ Назад", callback_data="menu")],
    ])


def services_menu(units: list[str]) -> InlineKeyboardMarkup:
    rows = []
    for unit in units:
        rows.append([
            InlineKeyboardButton(f"▶️ {unit}", callback_data=f"svc:start:{unit}"),
            InlineKeyboardButton("⏹", callback_data=f"svc:stop:{unit}"),
            InlineKeyboardButton("🔄", callback_data=f"svc:restart:{unit}"),
            InlineKeyboardButton("ℹ️", callback_data=f"svc:status:{unit}"),
            InlineKeyboardButton("📜", callback_data=f"svc:logs:{unit}"),
        ])
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data="menu")])
    return InlineKeyboardMarkup(rows)


def docker_menu(names: list[str]) -> InlineKeyboardMarkup:
    rows = []
    for name in names[:10]:
        rows.append([
            InlineKeyboardButton(f"▶️ {name}", callback_data=f"dock:start:{name}"),
            InlineKeyboardButton("⏹", callback_data=f"dock:stop:{name}"),
            InlineKeyboardButton("🔄", callback_data=f"dock:restart:{name}"),
            InlineKeyboardButton("📜", callback_data=f"dock:logs:{name}"),
        ])
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data="menu")])
    return InlineKeyboardMarkup(rows)


def confirm_keyboard(
    yes_data: str,
    no_data: str = "menu",
    yes_label: str = "✅ Да",
    no_label: str = "❌ Отмена",
) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(yes_label, callback_data=yes_data),
        InlineKeyboardButton(no_label, callback_data=no_data),
    ]])


def ping_menu(hosts: list[str]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for host in hosts:
        row.append(InlineKeyboardButton(host, callback_data=f"ping:{host}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data="menu")])
    return InlineKeyboardMarkup(rows)


def logs_menu(units: list[str]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for unit in units:
        rows.append([
            InlineKeyboardButton(f"📜 {unit}", callback_data=f"log:20:{unit}"),
            InlineKeyboardButton("50 строк", callback_data=f"log:50:{unit}"),
        ])
    rows.append([
        InlineKeyboardButton("📋 Системный журнал", callback_data="log:30:_kernel")
    ])
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data="menu")])
    return InlineKeyboardMarkup(rows)


def process_page_keyboard(
    procs: list[dict], page: int, total_pages: int
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    start = page * PROC_PAGE_SIZE
    for p in procs[start: start + PROC_PAGE_SIZE]:
        pid = p.get("pid") or 0
        name = (p.get("name") or "?")[:18]
        rows.append([
            InlineKeyboardButton(
                f"💀 {name} (pid {pid})", callback_data=f"kill_ask:{pid}"
            )
        ])
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀️", callback_data=f"top_page:{page - 1}"))
    nav.append(InlineKeyboardButton(f"{page + 1}/{total_pages}", callback_data="noop"))
    if page < total_pages - 1:
        nav.append(InlineKeyboardButton("▶️", callback_data=f"top_page:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton("⬅️ Назад", callback_data="menu")])
    return InlineKeyboardMarkup(rows)


def total_proc_pages(count: int) -> int:
    return max(1, math.ceil(count / PROC_PAGE_SIZE))
