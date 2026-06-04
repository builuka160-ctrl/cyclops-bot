#!/usr/bin/env python3
"""Alan Bot — персональный системный ИИ для Arch Linux.

Запуск:  python bot.py
Конфиг:  .env (см. .env.example)
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from dataclasses import dataclass, field

from telegram import InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

import keyboards as kb
import monitor
import services
import voice
from config import CONFIG

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("alan")

# ---------------------------------------------------------------------------
# Состояние
# ---------------------------------------------------------------------------

# Текущие тревоги (metric/svc:unit → уровень)
_alert_state: dict[str, str] = {}
# Время последней отправки тревоги по ключу
_alert_last_sent: dict[str, float] = {}
# Время подтверждения тревоги пользователем
_alert_confirmed: dict[str, float] = {}

# Таймауты повтора тревоги если не подтверждена (секунды)
_CONFIRM_TIMEOUTS: dict[str, int] = {
    "crit": 5 * 60,    # критические — повтор через 5 минут
    "warn": 15 * 60,   # предупреждения — повтор через 15 минут
    "down": 10 * 60,   # упавший сервис — повтор через 10 минут
}


@dataclass
class AlertRecord:
    timestamp: float
    text: str
    level: str = "info"


# История тревог — хранит последние N записей
_alert_history: deque[AlertRecord] = deque(maxlen=CONFIG.alert_history_size)

# Кэш последнего снапшота процессов (обновляется при просмотре)
_proc_cache: list[dict] = []


def _confirm_markup(key: str) -> InlineKeyboardMarkup:
    """Кнопка подтверждения тревоги."""
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Принял, разбираюсь", callback_data=f"ack:{key}")
    ]])


# ---------------------------------------------------------------------------
# Авторизация
# ---------------------------------------------------------------------------

def authorized(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id in CONFIG.allowed_users)


async def deny(update: Update) -> None:
    msg = update.effective_message
    if msg:
        await msg.reply_text(voice.say("denied"), parse_mode=ParseMode.MARKDOWN)


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------

async def _edit(query, text: str, markup: InlineKeyboardMarkup) -> None:
    """Редактировать сообщение, при ошибке — отправить новое."""
    try:
        await query.edit_message_text(
            text, parse_mode=ParseMode.MARKDOWN, reply_markup=markup
        )
    except Exception:  # noqa: BLE001 — сообщение не изменилось
        await query.message.reply_text(
            text, parse_mode=ParseMode.MARKDOWN, reply_markup=markup
        )


def _ports_report() -> str:
    ports = CONFIG.watch_ports
    if not ports:
        return (
            "Список локалхостов пуст.\n"
            "_Добавь порты в WATCH\\_PORTS в .env (напр. `80,3000,5432`)_"
        )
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
        lines.append(f"`{port:>5}`  `{name:<20}`  pid {pid}")
    if len(rows) > 40:
        lines.append(f"_…и ещё {len(rows) - 40} портов_")
    return "\n".join(lines)


def _alert_history_report() -> str:
    if not _alert_history:
        return f"*⚡ История тревог*\n\n_Тревог пока не было, {CONFIG.user_name}._"
    lines = [f"*⚡ История тревог* (последние {len(_alert_history)}):", ""]
    for rec in reversed(_alert_history):
        ts = time.strftime("%d.%m %H:%M", time.localtime(rec.timestamp))
        icon = "🔴" if rec.level == "crit" else ("🟡" if rec.level == "warn" else "ℹ️")
        # Берём первую строку текста тревоги без Markdown-разметки
        first_line = rec.text.splitlines()[0].replace("*", "").replace("`", "")[:80]
        lines.append(f"{icon} `{ts}` {first_line}")
    return "\n".join(lines)


def _level(value: float, warn: float, crit: float) -> str | None:
    if value >= crit:
        return "crit"
    if value >= warn:
        return "warn"
    return None


# ---------------------------------------------------------------------------
# Команды
# ---------------------------------------------------------------------------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    name = CONFIG.user_name
    text = (
        f"{voice.greet(name)}\n\n"
        f"Я — *Алан*, твой персональный системный ИИ. "
        f"Слежу за Arch Linux и управляю системой прямо из Telegram.\n\n"
        f"Выбери раздел, *{name}*:"
    )
    await update.effective_message.reply_text(
        text, parse_mode=ParseMode.MARKDOWN, reply_markup=kb.main_menu()
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    snap = monitor.take_snapshot()
    await update.effective_message.reply_text(
        monitor.format_status(snap),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.main_menu(),
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    name = CONFIG.user_name
    text = (
        f"*🧭 Панель управления Алана*\n"
        f"_Привет, {name}. Вот всё, что я умею:_\n\n"
        "*Мониторинг:*\n"
        "/status — общий статус систем\n"
        "/cpu — детально по ядрам + load avg\n"
        "/mem — оперативная память и swap\n"
        "/disk — все диски и партиции\n"
        "/net — сетевые интерфейсы\n"
        "/gpu — GPU (если есть nvidia-smi)\n"
        "/battery — батарея\n"
        "/temps — температурные датчики\n"
        "/top → /proc — процессы с пагинацией\n"
        "/listen — слушающие TCP-порты\n\n"
        "*Управление:*\n"
        "/services — systemd сервисы\n"
        "/docker — Docker контейнеры\n"
        "/ports — проверка локалхостов\n"
        "/logs — системный журнал\n"
        "/updates — проверка обновлений pacman\n"
        "/ping — пинг хостов\n"
        "/who — кто залогинен в системе\n\n"
        "*Прочее:*\n"
        "/history — история тревог\n"
        "/menu — главное меню\n"
        "/help — эта справка\n"
    )
    if CONFIG.reboot_allowed:
        text += "/reboot — перезагрузка (с подтверждением)\n"
    if CONFIG.shutdown_allowed:
        text += "/shutdown — выключение (с подтверждением)\n"
    await update.effective_message.reply_text(text, parse_mode=ParseMode.MARKDOWN)


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    await update.effective_message.reply_text(
        f"🧭 Главное меню, *{CONFIG.user_name}*. Выбери раздел:",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.main_menu(),
    )


async def cmd_cpu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    snap = monitor.take_snapshot()
    await update.effective_message.reply_text(
        monitor.format_cpu(snap),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.back_button("detail_menu"),
    )


async def cmd_mem(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    snap = monitor.take_snapshot()
    await update.effective_message.reply_text(
        monitor.format_memory(snap),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.back_button("detail_menu"),
    )


async def cmd_disk(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    snap = monitor.take_snapshot()
    await update.effective_message.reply_text(
        monitor.format_disk(snap),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.back_button("detail_menu"),
    )


async def cmd_net(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    snap = monitor.take_snapshot()
    await update.effective_message.reply_text(
        monitor.format_network(snap),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.back_button("detail_menu"),
    )


async def cmd_gpu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    snap = monitor.take_snapshot()
    await update.effective_message.reply_text(
        monitor.format_gpu(snap),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.back_button("detail_menu"),
    )


async def cmd_battery(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    snap = monitor.take_snapshot()
    await update.effective_message.reply_text(
        monitor.format_battery(snap),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.back_button("detail_menu"),
    )


async def cmd_temps(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    snap = monitor.take_snapshot()
    await update.effective_message.reply_text(
        monitor.format_temps(snap),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.back_button(),
    )


async def cmd_top(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Показать процессы с пагинацией и кнопками kill."""
    if not authorized(update):
        return await deny(update)
    global _proc_cache
    _proc_cache = monitor.get_processes(CONFIG.top_processes)
    total = kb.total_proc_pages(len(_proc_cache))
    text = monitor.format_processes_page(_proc_cache, 0)
    await update.effective_message.reply_text(
        text,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.process_page_keyboard(_proc_cache, 0, total),
    )


# Алиас /proc
cmd_proc = cmd_top


async def cmd_ports(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    await update.effective_message.reply_text(
        _ports_report(), parse_mode=ParseMode.MARKDOWN, reply_markup=kb.back_button()
    )


async def cmd_listen(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    await update.effective_message.reply_text(
        _listen_report(), parse_mode=ParseMode.MARKDOWN, reply_markup=kb.back_button()
    )


async def cmd_services(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    if not monitor.has_systemctl():
        await update.effective_message.reply_text("❌ systemctl недоступен.")
        return
    text = await services.list_watched_services(CONFIG.watch_services)
    await update.effective_message.reply_text(
        text,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.services_menu(CONFIG.watch_services),
    )


async def cmd_docker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    if not monitor.has_docker():
        await update.effective_message.reply_text("❌ docker недоступен.")
        return
    text = await services.docker_ps()
    names = await services.docker_names()
    await update.effective_message.reply_text(
        text,
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.docker_menu(names),
    )


async def cmd_logs(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    await update.effective_message.reply_text(
        "📜 Выбери источник журнала:",
        reply_markup=kb.logs_menu(CONFIG.watch_services),
    )


async def cmd_updates(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    if not monitor.has_pacman():
        await update.effective_message.reply_text("❌ pacman не найден.")
        return
    msg = await update.effective_message.reply_text("⏳ Проверяю обновления…")
    result = await services.pacman_check_updates()
    await msg.edit_text(result, parse_mode=ParseMode.MARKDOWN)


async def cmd_ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    # Если передан аргумент — пинговать его напрямую
    if context.args:
        host = context.args[0]
        msg = await update.effective_message.reply_text(f"⏳ Пингую `{host}`…",
                                                         parse_mode=ParseMode.MARKDOWN)
        ok, result = await services.ping_host(host)
        await msg.edit_text(result, parse_mode=ParseMode.MARKDOWN)
        return
    await update.effective_message.reply_text(
        "🌍 Выбери хост для пинга:",
        reply_markup=kb.ping_menu(CONFIG.ping_hosts),
    )


async def cmd_who(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    result = await services.who_logged_in()
    await update.effective_message.reply_text(
        result, parse_mode=ParseMode.MARKDOWN, reply_markup=kb.back_button()
    )


async def cmd_history(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    await update.effective_message.reply_text(
        _alert_history_report(),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.back_button(),
    )


async def cmd_reboot(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    if not CONFIG.reboot_allowed:
        await update.effective_message.reply_text(
            "❌ Перезагрузка запрещена конфигурацией.\n"
            "_Установи `REBOOT_ALLOWED=true` в .env_",
            parse_mode=ParseMode.MARKDOWN,
        )
        return
    await update.effective_message.reply_text(
        f"*{CONFIG.user_name}, перезагрузить систему?*\n\n"
        "Все несохранённые данные будут потеряны.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.confirm_keyboard("do_reboot", "menu", "🔄 Да, перезагрузить", "❌ Отмена"),
    )


async def cmd_shutdown(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not authorized(update):
        return await deny(update)
    if not CONFIG.shutdown_allowed:
        await update.effective_message.reply_text(
            "❌ Выключение запрещено конфигурацией.\n"
            "_Установи `SHUTDOWN_ALLOWED=true` в .env_",
            parse_mode=ParseMode.MARKDOWN,
        )
        return
    await update.effective_message.reply_text(
        f"*{CONFIG.user_name}, выключить систему?*\n\n"
        "Это полностью остановит компьютер.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=kb.confirm_keyboard("do_shutdown", "menu", "⚡ Да, выключить", "❌ Отмена"),
    )


# ---------------------------------------------------------------------------
# Callback-хэндлер (кнопки)
# ---------------------------------------------------------------------------

async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not authorized(update):
        await query.answer("Доступ запрещён", show_alert=True)
        return

    await query.answer()
    data: str = query.data or ""

    # --- Главное меню ---
    if data == "menu":
        return await _edit(
            query,
            f"🧭 Главное меню, *{CONFIG.user_name}*. Выбери раздел:",
            kb.main_menu(),
        )

    if data == "noop":
        return

    # --- Подтверждение тревоги ---
    if data.startswith("ack:"):
        key = data[4:]
        _alert_confirmed[key] = time.time()
        level = _alert_state.get(key, "")
        icon = "🔴" if level == "crit" else ("🟡" if level == "warn" else "🟠")
        label = key.replace("svc:", "сервис ").upper()
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception:  # noqa: BLE001
            pass
        await query.answer(f"Принято. Слежу за {label}.", show_alert=False)
        return

    # --- Статус ---
    if data == "status":
        snap = monitor.take_snapshot()
        return await _edit(query, monitor.format_status(snap), kb.main_menu())

    # --- Процессы ---
    if data == "top":
        global _proc_cache
        _proc_cache = monitor.get_processes(CONFIG.top_processes)
        total = kb.total_proc_pages(len(_proc_cache))
        text = monitor.format_processes_page(_proc_cache, 0)
        return await _edit(query, text, kb.process_page_keyboard(_proc_cache, 0, total))

    if data.startswith("top_page:"):
        page = int(data.split(":")[1])
        if not _proc_cache:
            _proc_cache = monitor.get_processes(CONFIG.top_processes)
        total = kb.total_proc_pages(len(_proc_cache))
        text = monitor.format_processes_page(_proc_cache, page)
        return await _edit(query, text, kb.process_page_keyboard(_proc_cache, page, total))

    # --- Kill процесс ---
    if data.startswith("kill_ask:"):
        pid = int(data.split(":")[1])
        info = services.process_info(pid)
        if info is None:
            return await _edit(
                query,
                f"⚠️ Процесс PID {pid} уже не существует.",
                kb.back_button("top"),
            )
        return await _edit(
            query,
            f"💀 *Завершить процесс?*\n\n{info}",
            kb.confirm_keyboard(f"kill_yes:{pid}", "top", "💀 Да, завершить", "❌ Отмена"),
        )

    if data.startswith("kill_yes:"):
        pid = int(data.split(":")[1])
        ok, msg = await services.kill_process(pid)
        phrase = voice.say("process_killed") if ok else ""
        icon = "✅" if ok else "⚠️"
        text = f"{icon} {msg}\n\n{phrase}" if phrase else f"{icon} {msg}"
        _proc_cache.clear()
        return await _edit(query, text, kb.back_button("top"))

    # --- Подробные метрики ---
    if data == "detail_menu":
        snap = monitor.take_snapshot()
        return await _edit(query, monitor.format_status(snap), kb.detail_menu())

    if data == "detail_cpu":
        snap = monitor.take_snapshot()
        return await _edit(query, monitor.format_cpu(snap), kb.back_button("detail_menu"))

    if data == "detail_ram":
        snap = monitor.take_snapshot()
        return await _edit(query, monitor.format_memory(snap), kb.back_button("detail_menu"))

    if data == "detail_disk":
        snap = monitor.take_snapshot()
        return await _edit(query, monitor.format_disk(snap), kb.back_button("detail_menu"))

    if data == "detail_net":
        snap = monitor.take_snapshot()
        return await _edit(query, monitor.format_network(snap), kb.back_button("detail_menu"))

    if data == "detail_gpu":
        snap = monitor.take_snapshot()
        return await _edit(query, monitor.format_gpu(snap), kb.back_button("detail_menu"))

    if data == "detail_battery":
        snap = monitor.take_snapshot()
        return await _edit(query, monitor.format_battery(snap), kb.back_button("detail_menu"))

    if data == "temps":
        snap = monitor.take_snapshot()
        return await _edit(query, monitor.format_temps(snap), kb.back_button())

    # --- Сервисы ---
    if data == "svc_menu":
        if not monitor.has_systemctl():
            return await _edit(query, "❌ systemctl недоступен.", kb.back_button())
        text = await services.list_watched_services(CONFIG.watch_services)
        return await _edit(query, text, kb.services_menu(CONFIG.watch_services))

    if data.startswith("svc:"):
        parts = data.split(":", 2)
        action, unit = parts[1], parts[2]
        if action == "logs":
            result = await services.journalctl_tail(unit, 30)
            return await _edit(
                query,
                f"*📜 Журнал `{unit}`:*\n\n{result}",
                kb.back_button("svc_menu"),
            )
        ok, out = await services.systemctl(action, unit)
        phrase = {
            "start": voice.say("engine_up"),
            "stop": voice.say("engine_down"),
            "restart": voice.say("restart"),
        }.get(action, "")
        icon = "✅" if ok else "⚠️"
        body = out[:1500]
        text = f"{icon} `systemctl {action} {unit}`"
        if phrase:
            text += f"\n\n{phrase}"
        text += f"\n\n```\n{body}\n```"
        return await _edit(query, text, kb.services_menu(CONFIG.watch_services))

    # --- Docker ---
    if data == "dock_menu":
        if not monitor.has_docker():
            return await _edit(query, "❌ docker недоступен.", kb.back_button())
        text = await services.docker_ps()
        names = await services.docker_names()
        return await _edit(query, text, kb.docker_menu(names))

    if data.startswith("dock:"):
        parts = data.split(":", 2)
        action, name = parts[1], parts[2]
        if action == "logs":
            result = await services.docker_logs(name, 30)
            return await _edit(query, result, kb.back_button("dock_menu"))
        ok, out = await services.docker_action(action, name)
        phrase = {
            "start": voice.say("engine_up"),
            "stop": voice.say("engine_down"),
            "restart": voice.say("restart"),
        }.get(action, "")
        icon = "✅" if ok else "⚠️"
        text = f"{icon} `docker {action} {name}`"
        if phrase:
            text += f"\n\n{phrase}"
        text += f"\n\n```\n{out[:1000]}\n```"
        return await _edit(query, text, kb.back_button("dock_menu"))

    # --- Порты ---
    if data == "ports":
        return await _edit(query, _ports_report(), kb.back_button())

    if data == "listen":
        return await _edit(query, _listen_report(), kb.back_button())

    # --- Пинг ---
    if data == "ping_menu":
        return await _edit(
            query,
            "🌍 Выбери хост для пинга:",
            kb.ping_menu(CONFIG.ping_hosts),
        )

    if data.startswith("ping:"):
        host = data.split(":", 1)[1]
        await query.edit_message_text(
            f"⏳ Пингую `{host}`…", parse_mode=ParseMode.MARKDOWN
        )
        ok, result = await services.ping_host(host)
        return await _edit(query, result, kb.back_button("ping_menu"))

    # --- Обновления ---
    if data == "updates":
        if not monitor.has_pacman():
            return await _edit(query, "❌ pacman не найден.", kb.back_button())
        await query.edit_message_text("⏳ Проверяю обновления…")
        result = await services.pacman_check_updates()
        return await _edit(query, result, kb.back_button())

    # --- Журнал ---
    if data == "logs_menu":
        return await _edit(
            query,
            "📜 Выбери источник журнала:",
            kb.logs_menu(CONFIG.watch_services),
        )

    if data.startswith("log:"):
        parts = data.split(":", 2)
        lines_count = int(parts[1])
        unit = parts[2]
        await query.edit_message_text("⏳ Загружаю журнал…")
        result = await services.journalctl_tail(unit, lines_count)
        label = "Системный журнал" if unit == "_kernel" else f"Журнал `{unit}`"
        return await _edit(
            query,
            f"*📜 {label} ({lines_count} строк):*\n\n{result}",
            kb.back_button("logs_menu"),
        )

    # --- Кто в сети ---
    if data == "who":
        result = await services.who_logged_in()
        return await _edit(query, result, kb.back_button())

    # --- История тревог ---
    if data == "alert_history":
        return await _edit(query, _alert_history_report(), kb.back_button())

    # --- Перезагрузка / выключение ---
    if data == "do_reboot":
        if not CONFIG.reboot_allowed:
            return await _edit(query, "❌ Перезагрузка запрещена.", kb.back_button())
        phrase = voice.say("reboot")
        ok, msg = await services.system_reboot()
        icon = "✅" if ok else "⚠️"
        return await _edit(query, f"{icon} {msg}\n\n{phrase}", kb.back_button())

    if data == "do_shutdown":
        if not CONFIG.shutdown_allowed:
            return await _edit(query, "❌ Выключение запрещено.", kb.back_button())
        phrase = voice.say("power_off")
        ok, msg = await services.system_shutdown()
        icon = "✅" if ok else "⚠️"
        return await _edit(query, f"{icon} {msg}\n\n{phrase}", kb.back_button())

    await _edit(query, "⚠️ Неизвестная команда.", kb.main_menu())


# ---------------------------------------------------------------------------
# Фоновый мониторинг
# ---------------------------------------------------------------------------

async def _send_alert(context, text: str, key: str, level: str) -> None:
    """Отправить тревогу всем пользователям с кнопкой подтверждения."""
    markup = _confirm_markup(key)
    for uid in CONFIG.allowed_users:
        try:
            await context.bot.send_message(
                uid, text, parse_mode=ParseMode.MARKDOWN, reply_markup=markup
            )
        except Exception as e:  # noqa: BLE001
            log.warning("Не удалось отправить алерт %s: %s", uid, e)
    _alert_last_sent[key] = time.time()


async def _send_recovery(context, text: str) -> None:
    """Отправить восстановление без кнопки подтверждения."""
    for uid in CONFIG.allowed_users:
        try:
            await context.bot.send_message(
                uid, text, parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:  # noqa: BLE001
            log.warning("Не удалось отправить восстановление %s: %s", uid, e)


def _needs_repeat(key: str, level: str) -> bool:
    """True если тревога не подтверждена и таймаут истёк — надо повторить."""
    now = time.time()
    timeout = _CONFIRM_TIMEOUTS.get(level, 15 * 60)
    last_sent = _alert_last_sent.get(key, 0)
    # Не слать повтор чаще чем раз в timeout секунд
    if now - last_sent < timeout:
        return False
    # Если подтверждена недавно (в пределах timeout) — не повторять
    confirmed_at = _alert_confirmed.get(key, 0)
    if confirmed_at > last_sent:
        return False
    return True


async def monitor_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Периодическая проверка метрик и сервисов, рассылка тревог с подтверждением."""
    th = CONFIG.thresholds
    snap = monitor.take_snapshot()
    name = CONFIG.user_name
    now = time.time()

    checks: dict[str, tuple[float, float, float]] = {
        "cpu":  (snap.cpu,  th.cpu_warn,  th.cpu_crit),
        "ram":  (snap.ram,  th.ram_warn,  th.ram_crit),
        "disk": (snap.disk, th.disk_warn, th.disk_crit),
        "swap": (snap.swap, th.swap_warn, th.swap_crit),
    }
    if snap.temp is not None:
        checks["temp"] = (snap.temp, th.temp_warn, th.temp_crit)
    if snap.load1 > 0:
        checks["load"] = (snap.load1, th.load_warn, th.load_crit)

    values = {
        "cpu": snap.cpu, "ram": snap.ram, "disk": snap.disk,
        "swap": snap.swap, "temp": snap.temp or 0, "load": snap.load1,
    }

    for metric, (val, warn, crit) in checks.items():
        level = _level(val, warn, crit)
        prev = _alert_state.get(metric)

        if level and level != prev:
            # Новая тревога или эскалация
            phrase = voice.alert(f"{metric}_{level}", name)
            alert_text = f"{phrase}\n`{metric.upper()}` = {val:.0f}"
            _alert_state[metric] = level
            _alert_confirmed.pop(metric, None)
            _alert_history.append(AlertRecord(timestamp=now, text=alert_text, level=level))
            await _send_alert(context, alert_text, metric, level)

        elif level and level == prev and _needs_repeat(metric, level):
            # Тревога продолжается, не подтверждена — повторить
            timeout_min = _CONFIRM_TIMEOUTS.get(level, 900) // 60
            phrase = voice.alert(f"{metric}_{level}", name)
            repeat_text = (
                f"🔁 *Повтор тревоги* — не подтверждена {timeout_min} мин\n\n"
                f"{phrase}\n`{metric.upper()}` = {val:.0f}"
            )
            _alert_history.append(AlertRecord(timestamp=now, text=repeat_text, level=level))
            await _send_alert(context, repeat_text, metric, level)

        elif level is None and prev is not None:
            # Восстановление
            rec_text = f"{voice.alert('recovered', name)}\n`{metric.upper()}` вернулся в норму."
            _alert_state.pop(metric, None)
            _alert_confirmed.pop(metric, None)
            _alert_last_sent.pop(metric, None)
            _alert_history.append(AlertRecord(timestamp=now, text=rec_text, level="info"))
            await _send_recovery(context, rec_text)

    # Проверка сервисов
    for unit in CONFIG.watch_services:
        active = await services.service_active(unit)
        key = f"svc:{unit}"
        prev = _alert_state.get(key)

        if not active and prev != "down":
            text = f"{voice.alert('service_down', name)}\nСервис `{unit}` упал!"
            _alert_state[key] = "down"
            _alert_confirmed.pop(key, None)
            _alert_history.append(AlertRecord(timestamp=now, text=text, level="crit"))
            await _send_alert(context, text, key, "down")

        elif not active and prev == "down" and _needs_repeat(key, "down"):
            timeout_min = _CONFIRM_TIMEOUTS["down"] // 60
            text = (
                f"🔁 *Повтор* — сервис `{unit}` всё ещё не работает "
                f"({timeout_min} мин без подтверждения)"
            )
            _alert_history.append(AlertRecord(timestamp=now, text=text, level="crit"))
            await _send_alert(context, text, key, "down")

        elif active and prev == "down":
            text = f"{voice.alert('recovered', name)}\nСервис `{unit}` снова active."
            _alert_state.pop(key, None)
            _alert_confirmed.pop(key, None)
            _alert_last_sent.pop(key, None)
            _alert_history.append(AlertRecord(timestamp=now, text=text, level="info"))
            await _send_recovery(context, text)


# ---------------------------------------------------------------------------
# Точка входа
# ---------------------------------------------------------------------------

def main() -> None:
    CONFIG.validate()

    try:
        asyncio.get_event_loop()
    except RuntimeError:
        asyncio.set_event_loop(asyncio.new_event_loop())

    app = Application.builder().token(CONFIG.token).build()

    # Команды мониторинга
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("cpu", cmd_cpu))
    app.add_handler(CommandHandler("mem", cmd_mem))
    app.add_handler(CommandHandler("disk", cmd_disk))
    app.add_handler(CommandHandler("net", cmd_net))
    app.add_handler(CommandHandler("gpu", cmd_gpu))
    app.add_handler(CommandHandler("battery", cmd_battery))
    app.add_handler(CommandHandler("temps", cmd_temps))
    app.add_handler(CommandHandler("top", cmd_top))
    app.add_handler(CommandHandler("proc", cmd_proc))
    app.add_handler(CommandHandler("listen", cmd_listen))

    # Команды управления
    app.add_handler(CommandHandler("services", cmd_services))
    app.add_handler(CommandHandler("docker", cmd_docker))
    app.add_handler(CommandHandler("ports", cmd_ports))
    app.add_handler(CommandHandler("logs", cmd_logs))
    app.add_handler(CommandHandler("updates", cmd_updates))
    app.add_handler(CommandHandler("ping", cmd_ping))
    app.add_handler(CommandHandler("who", cmd_who))

    # Прочее
    app.add_handler(CommandHandler("history", cmd_history))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("reboot", cmd_reboot))
    app.add_handler(CommandHandler("shutdown", cmd_shutdown))

    app.add_handler(CallbackQueryHandler(on_button))

    # Фоновый мониторинг
    if app.job_queue:
        app.job_queue.run_repeating(
            monitor_job, interval=CONFIG.monitor_interval, first=15
        )
    else:
        log.warning("JobQueue недоступен — установи python-telegram-bot[job-queue].")

    log.info(
        "Alan Bot запущен. Владелец: %s. Allowed users: %s",
        CONFIG.user_name, CONFIG.allowed_users,
    )
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
