"""Голос Алана. Фразы для разных состояний системы.

Каждое состояние имеет английскую фразу + русскую расшифровку.
"""
from __future__ import annotations

import random

# Каждая запись: (английская фраза, русский перевод)
PHRASES: dict[str, list[tuple[str, str]]] = {
    # --- Приветствие / запуск ---
    "welcome": [
        ("Alan online. All systems operational.",
         "Алан в сети. Все системы работают."),
    ],
    "all_ok": [
        ("Diagnostics complete. All parameters nominal.",
         "Диагностика завершена. Все параметры в норме."),
        ("Running at full capacity.",
         "Работаю на полной мощности."),
    ],
    "shutdown": [
        ("Initiating shutdown sequence.",
         "Запускаю последовательность отключения."),
        ("Going dark. Standing by.",
         "Перехожу в режим ожидания."),
    ],

    # --- CPU ---
    "cpu_warn": [
        ("Caution: processor load elevated.",
         "Осторожно: нагрузка на процессор повышена."),
    ],
    "cpu_crit": [
        ("Alert: processor overload. Performance may degrade.",
         "Тревога: перегрузка процессора. Возможно снижение производительности."),
        ("CPU threshold exceeded. Throttling active.",
         "Превышен порог CPU. Активировано ограничение частоты."),
    ],

    # --- Температура ---
    "temp_warn": [
        ("Warning: thermal readings above normal.",
         "Внимание: показания температурных датчиков выше нормы."),
    ],
    "temp_crit": [
        ("Critical: thermal threshold breached. Immediate action required.",
         "Критично: превышен тепловой порог. Требуются срочные действия."),
        ("Core temperature critical. Emergency cooling recommended.",
         "Критическая температура ядра. Рекомендуется экстренное охлаждение."),
    ],

    # --- RAM ---
    "ram_warn": [
        ("Warning: memory pressure increasing.",
         "Внимание: нагрузка на память растёт."),
    ],
    "ram_crit": [
        ("Alert: memory resources depleted. System stability at risk.",
         "Тревога: ресурсы памяти исчерпаны. Стабильность системы под угрозой."),
    ],

    # --- Диск ---
    "disk_warn": [
        ("Warning: storage running low.",
         "Внимание: место на диске заканчивается."),
        ("Disk space below safe threshold.",
         "Объём диска ниже безопасного порога."),
    ],
    "disk_crit": [
        ("Alert: storage critically low. Data loss possible.",
         "Тревога: критически мало места на диске. Возможна потеря данных."),
        ("Storage failure imminent. Recommend immediate cleanup.",
         "Хранилище на грани отказа. Рекомендую немедленную очистку."),
    ],

    # --- Сервисы упали ---
    "service_down": [
        ("Warning: subsystem failure detected.",
         "Внимание: обнаружен отказ подсистемы."),
        ("Service anomaly registered. Intervention required.",
         "Зафиксирована аномалия сервиса. Требуется вмешательство."),
    ],
    "recovered": [
        ("Anomaly resolved. Systems back online.",
         "Аномалия устранена. Системы возвращены в сеть."),
        ("All clear. Resuming normal operations.",
         "Угроза миновала. Возобновляется штатная работа."),
    ],

    # --- Действия с сервисами ---
    "engine_up": [
        ("Service online. Ready.",
         "Сервис запущен. Готов к работе."),
        ("Subsystem activated.",
         "Подсистема активирована."),
    ],
    "engine_down": [
        ("Service offline. Standing by.",
         "Сервис остановлен. Режим ожидания."),
    ],
    "restart": [
        ("Restarting service. Stand by.",
         "Перезапускаю сервис. Ожидайте."),
    ],
    "decoy": [
        ("Deploying countermeasure.",
         "Применяю контрмеру."),
    ],

    # --- Прочее ---
    "denied": [
        ("Unauthorized. Access denied.",
         "Неавторизованный запрос. Доступ запрещён."),
    ],
}


def say(key: str) -> str:
    """Вернуть отформатированную фразу Алана для заданного состояния."""
    options = PHRASES.get(key)
    if not options:
        return ""
    en, ru = random.choice(options)
    return f"🔊 _«{en}»_\n{ru}"


def severity_phrase(metric: str, level: str) -> str:
    """level: 'warn' | 'crit'. metric: 'cpu' | 'ram' | 'disk' | 'temp'."""
    return say(f"{metric}_{level}")
