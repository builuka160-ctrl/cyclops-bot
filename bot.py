#!/usr/bin/env python3
"""Cyclops Bot — мониторинг и управление Arch Linux в стиле Циклопа (Subnautica).

Запуск:  python bot.py
Конфиг:  .env (см. .env.example)
"""
from __future__ import annotations

import asyncio
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

import monitor
import services
import voice
from config import CONFIG

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("cyclops")

# Состояние последних тревог, чтобы не спамить одинаковыми алертами
_alert_state: dict[str, str] = {}


# ----------------- доступ -----------------

def authorized(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id in CONFIG.allowed_users)


async def deny(update: Update) -> None:
    msg = update.effective_message
    if msg:
        await msg.reply_text(voice.say("denied"), parse_mode=ParseMode.MARKDOWN)


# ----------------- клавиатуры -----------------

def main_menu() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton("📊 Статус", callback_data="status"),
         InlineKeyboardButton("🔥 Процессы", callback_data="top")],
        [InlineKeyboardButton("🛠 Сервисы", callback_data="svc_menu"),
         InlineKeyboardButton("🐳 Docker", callback_data="dock_menu")],
        [InlineKeyboardButton("🌐 Локалхосты", callback_data="ports"),
         InlineKeyboardButton("🔌 Порты (listen)", callback_data="listen")],
        [InlineKeyboardButton("🔄 Обновить", callback_data="status")],
    ]
    return InlineKeyboardMarkup(rows)


def back_button() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ В меню", callback_data="menu")]])


def services_menu() -> InlineKeyboardMarkup:
    rows = []
    for unit in CONFIG.watch_services:
        rows.append([
            InlineKeyboardButton(f"▶️ {unit}", callback_data=f"svc:start:{unit}"),
            InlineKeyboardButton("⏹", callback_data=f"svc:stop:{unit}"),
            InlineKeyboardButton("🔄", callback_data=f"svc:restart:{unit}"),
            InlineKeyboardButton("ℹ️", callback_data=f"svc:status:{unit}"),
        ])
    rows.append([InlineKeyboardButton("⬅️ В меню", callback_data="menu")])
    return InlineKeyboardMarkup(rows)


# ----------------- команды -----------------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    text = (
        f"{voice.say('welcome')}\n\n"
        "Я — бортовой ИИ *Циклопа*. Слежу за состоянием корабля (твоего Arch Linux) "
        "и помогаю управлять системами с телефона.\n\n"
        "Выбери систему:"
    )
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.MARKDOWN, reply_markup=main_menu()
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    snap = monitor.take_snapshot()
    await update.effective_message.reply_text(
        monitor.format_status(snap),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=main_menu(),
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    text = (
        "*🧭 Командный мостик Циклопа*\n\n"
        "/start — приветствие и меню\n"
        "/status — состояние систем\n"
        "/top — топ процессов\n"
        "/services — наблюдаемые сервисы\n"
        "/docker — docker-контейнеры\n"
        "/ports — проверка локалхостов\n"
        "/listen — слушающие порты\n"
        "/menu — главное меню\n"
        "/help — эта справка"
    )
    await update.effective_message.reply_text(text, parse_mode=ParseMode.MARKDOWN)


# ----------------- callback (кнопки) -----------------

async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not authorized(update):
        await query.answer("Доступ запрещён", show_alert=True)
        return
    await query.answer()
    data = query.data or ""

    async def edit(text: str, markup: InlineKeyboardMarkup) -> None:
        try:
            await query.edit_message_text(
                text, parse_mode=ParseMode.MARKDOWN, reply_markup=markup
            )
        except Exception:  # noqa: BLE001 — сообщение не изменилось и т.п.
            await query.message.reply_text(
                text, parse_mode=ParseMode.MARKDOWN, reply_markup=markup
            )

    if data == "menu":
        return await edit("🧭 Главное меню. Выбери систему:", main_menu())

    if data == "status":
        snap = monitor.take_snapshot()
        return await edit(monitor.format_status(snap), main_menu())

    if data == "top":
        return await edit(monitor.top_processes(), back_button())

    if data == "svc_menu":
        if not monitor.has_systemctl():
            return await edit("❌ systemctl недоступен на этой машине.", back_button())
        text = await services.list_watched_services(CONFIG.watch_services)
        return await edit(text, services_menu())

    if data == "dock_menu":
        if not monitor.has_docker():
            return await edit("❌ docker недоступен на этой машине.", back_button())
        text = await services.docker_ps()
        rows = []
        for name in (await services.docker_names())[:10]:
            rows.append([
                InlineKeyboardButton(f"▶️ {name}", callback_data=f"dock:start:{name}"),
                InlineKeyboardButton("⏹", callback_data=f"dock:stop:{name}"),
                InlineKeyboardButton("🔄", callback_data=f"dock:restart:{name}"),
            ])
        rows.append([InlineKeyboardButton("⬅️ В меню", callback_data="menu")])
        return await edit(text, InlineKeyboardMarkup(rows))

    if data == "ports":
        return await edit(_ports_report(), back_button())

    if data == "listen":
        return await edit(_listen_report(), back_button())

    if data.startswith("svc:"):
        _, action, unit = data.split(":", 2)
        ok, out = await services.systemctl(action, unit)
        phrase = {
            "start": voice.say("engine_up"),
            "stop": voice.say("engine_down"),
            "restart": voice.say("restart"),
        }.get(action, "")
        head = "✅" if ok else "⚠️"
        body = out[:1500]
        text = f"{head} `systemctl {action} {unit}`\n\n{phrase}\n\n```\n{body}\n```"
        return await edit(text, services_menu())

    if data.startswith("dock:"):
        _, action, name = data.split(":", 2)
        ok, out = await services.docker_action(action, name)
        phrase = {
            "start": voice.say("engine_up"),
            "stop": voice.say("engine_down"),
            "restart": voice.say("restart"),
        }.get(action, "")
        head = "✅" if ok else "⚠️"
        text = f"{head} `docker {action} {name}`\n\n{phrase}\n\n```\n{out[:1000]}\n```"
        return await edit(text, back_button())

    await edit("Неизвестная команда.", main_menu())


# ----------------- отчёты по портам -----------------

def _ports_report() -> str:
    ports = CONFIG.watch_ports
    if not ports:
        return ("Список локалхостов пуст. Добавь порты в WATCH_PORTS в .env "
                "(напр. 80,3000,5432).")
    lines = ["*🌐 Локалхосты:*", ""]
    for p in ports:
        try:
            port = int(p)
        except ValueError:
            continue
        up = monitor.check_port(port)
        mark = "🟢" if up else "🔴"
        state = "доступен" if up else "не отвечает"
        lines.append(f"{mark} `127.0.0.1:{port}` — {state}")
    return "\n".join(lines)


def _listen_report() -> str:
    rows = monitor.listening_ports()
    if not rows:
        return "Слушающих портов не найдено (или нет прав)."
    lines = ["*🔌 Слушающие TCP-порты:*", ""]
    for port, name, pid in rows[:40]:
        lines.append(f"`{port:>5}`  {name}  (pid {pid})")
    return "\n".join(lines)


# ----------------- фоновый мониторинг -----------------

async def cmd_ports(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    await update.effective_message.reply_text(
        _ports_report(), parse_mode=ParseMode.MARKDOWN, reply_markup=back_button()
    )


async def cmd_listen(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    await update.effective_message.reply_text(
        _listen_report(), parse_mode=ParseMode.MARKDOWN, reply_markup=back_button()
    )


async def cmd_top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    await update.effective_message.reply_text(
        monitor.top_processes(), parse_mode=ParseMode.MARKDOWN, reply_markup=back_button()
    )


async def cmd_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    text = await services.list_watched_services(CONFIG.watch_services)
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.MARKDOWN, reply_markup=services_menu()
    )


async def cmd_docker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    text = await services.docker_ps()
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.MARKDOWN, reply_markup=back_button()
    )


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    await update.effective_message.reply_text(
        "🧭 Главное меню. Выбери систему:", reply_markup=main_menu()
    )


def _level(value: float, warn: float, crit: float) -> str | None:
    if value >= crit:
        return "crit"
    if value >= warn:
        return "warn"
    return None


async def monitor_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Периодическая проверка метрик и сервисов, рассылка тревог."""
    th = CONFIG.thresholds
    snap = monitor.take_snapshot()

    checks = {
        "cpu": _level(snap.cpu, th.cpu_warn, th.cpu_crit),
        "ram": _level(snap.ram, th.ram_warn, th.ram_crit),
        "disk": _level(snap.disk, th.disk_warn, th.disk_crit),
    }
    if snap.temp is not None:
        checks["temp"] = _level(snap.temp, th.temp_warn, th.temp_crit)

    alerts: list[str] = []
    values = {"cpu": snap.cpu, "ram": snap.ram, "disk": snap.disk, "temp": snap.temp or 0}
    for metric, level in checks.items():
        prev = _alert_state.get(metric)
        if level and level != prev:
            phrase = voice.severity_phrase(metric, level)
            alerts.append(f"{phrase}\n`{metric.upper()}` = {values[metric]:.0f}")
            _alert_state[metric] = level
        elif level is None and prev is not None:
            # пришли в норму
            alerts.append(f"{voice.say('recovered')}\n`{metric.upper()}` снова в норме.")
            _alert_state.pop(metric, None)

    # Проверка наблюдаемых сервисов
    for unit in CONFIG.watch_services:
        active = await services.service_active(unit)
        key = f"svc:{unit}"
        prev = _alert_state.get(key)
        if not active and prev != "down":
            alerts.append(f"{voice.say('service_down')}\nСервис `{unit}` упал!")
            _alert_state[key] = "down"
        elif active and prev == "down":
            alerts.append(f"{voice.say('recovered')}\nСервис `{unit}` снова active.")
            _alert_state.pop(key, None)

    if alerts:
        text = "\n\n".join(alerts)
        for uid in CONFIG.allowed_users:
            try:
                await context.bot.send_message(uid, text, parse_mode=ParseMode.MARKDOWN)
            except Exception as e:  # noqa: BLE001
                log.warning("Не удалось отправить алерт %s: %s", uid, e)


# ----------------- запуск -----------------

def main() -> None:
    CONFIG.validate()

    # Python 3.12+/3.14: asyncio.get_event_loop() больше не создаёт цикл сам.
    # PTB вызывает его внутри run_polling — поэтому гарантируем наличие цикла.
    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())

    app = Application.builder().token(CONFIG.token).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("top", cmd_top))
    app.add_handler(CommandHandler("services", cmd_services))
    app.add_handler(CommandHandler("docker", cmd_docker))
    app.add_handler(CommandHandler("ports", cmd_ports))
    app.add_handler(CommandHandler("listen", cmd_listen))
    app.add_handler(CallbackQueryHandler(on_button))

    # Фоновый мониторинг
    if app.job_queue:
        app.job_queue.run_repeating(
            monitor_job, interval=CONFIG.monitor_interval, first=10
        )
    else:
        log.warning("JobQueue недоступен — установи python-telegram-bot[job-queue].")

    log.info("Cyclops Bot на связи. Allowed users: %s", CONFIG.allowed_users)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
