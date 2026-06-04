"""Голос Циклопа (Subnautica). Фразы для разных состояний системы.

Каждое состояние имеет английскую фразу из игры + русскую расшифровку.
"""
from __future__ import annotations

import random

# Каждая запись: (английская фраза из игры, русский перевод)
PHRASES: dict[str, list[tuple[str, str]]] = {
    # --- Приветствие / запуск ---
    "welcome": [
        ("Welcome aboard, captain. All systems online.",
         "Добро пожаловать на борт, капитан. Все системы активны."),
    ],
    "all_ok": [
        ("All systems nominal. Ahead standard.",
         "Все системы в норме. Нормальный ход."),
        ("Engine powering up.", "Двигатель запущен."),
    ],
    "shutdown": [
        ("Engine powering down.", "Двигатель остановлен."),
        ("Rig for silent running.", "Тихий ход."),
    ],

    # --- CPU / двигатель ---
    "cpu_warn": [
        ("Warning: Engine overheat.", "Внимание: перегрев двигателя!"),
    ],
    "cpu_crit": [
        ("Warning: Engine temp critical.", "Внимание: критическая температура двигателя!"),
        ("Ahead flank. Emergency speed.", "Самый полный ход. Аварийная скорость."),
    ],

    # --- Температура железа ---
    "temp_warn": [
        ("Warning: Engine overheat.", "Внимание: перегрев двигателя!"),
    ],
    "temp_crit": [
        ("Warning: Fire detected.", "Внимание: обнаружен пожар!"),
        ("Fire neutralization system active.", "Активирована система пожаротушения."),
    ],

    # --- RAM ---
    "ram_warn": [
        ("Warning: Some systems need attention.", "Требуется проверка некоторых систем."),
    ],
    "ram_crit": [
        ("Emergency power only. Oxygen production offline.",
         "Внимание: работает аварийный источник питания. Выработка кислорода отключена."),
    ],

    # --- Диск / корпус ---
    "disk_warn": [
        ("Warning: External hull damage detected.",
         "Внимание: обнаружены внешние повреждения корпуса!"),
        ("Hull integrity low.", "Внимание: корпус повреждён!"),
    ],
    "disk_crit": [
        ("Hull integrity critical.", "Внимание: критические повреждения!"),
        ("Emergency. Hull failure imminent. Abandon ship!",
         "Внимание: неизбежно разрушение корпуса! Покиньте судно!"),
    ],

    # --- Сервисы упали / угроза ---
    "service_down": [
        ("Warning: Creature attack.", "Внимание: нападение существа!"),
        ("Warning: Some systems need attention.", "Требуется проверка некоторых систем."),
    ],
    "recovered": [
        ("Fire extinguished. Air scrubbers initiated.",
         "Пожар потушен. Запущены газоочистители."),
        ("All systems online.", "Все системы активны."),
    ],

    # --- Действия с сервисами ---
    "engine_up": [
        ("Engine powering up.", "Двигатель запущен."),
        ("Ahead standard.", "Нормальный ход."),
    ],
    "engine_down": [
        ("Engine powering down.", "Двигатель остановлен."),
    ],
    "restart": [
        ("Rig for silent running... and ahead standard.",
         "Тихий ход... и снова нормальный ход."),
    ],
    "decoy": [
        ("Deploying decoy.", "Применение приманки."),
    ],

    # --- Прочее ---
    "denied": [
        ("Warning: Unauthorized access. Abandon ship!",
         "Внимание: несанкционированный доступ! Покиньте судно!"),
    ],
}


def say(key: str) -> str:
    """Вернуть отформатированную фразу Циклопа для заданного состояния."""
    options = PHRASES.get(key)
    if not options:
        return ""
    en, ru = random.choice(options)
    return f"🔊 _«{en}»_\n{ru}"


def severity_phrase(metric: str, level: str) -> str:
    """level: 'warn' | 'crit'. metric: 'cpu' | 'ram' | 'disk' | 'temp'."""
    return say(f"{metric}_{level}")
