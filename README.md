# 🤖 Alan Bot

Telegram-бот для **Arch Linux**, который следит за состоянием системы и позволяет
управлять ею с телефона. Системный ИИ **Алан** озвучивает события стилизованными фразами.

> *«Alan online. All systems operational.»*

## Возможности

**Мониторинг (с автотревогами):**
- CPU, RAM, Swap, диск `/`, температура железа, load average, сеть, аптайм
- Фоновая проверка по таймеру — при превышении порогов бот сам пишет тревогу
- Возврат в норму тоже озвучивается («Fire extinguished…»)

**Управление с телефона (кнопки в чате):**
- 🛠 **systemd**: start / stop / restart / status наблюдаемых сервисов
- 🐳 **Docker**: список контейнеров + start / stop / restart
- 🌐 **Локалхосты**: проверка доступности заданных портов на `127.0.0.1`
- 🔌 **Порты**: список всех слушающих TCP-портов с именами процессов
- 🔥 Топ процессов по CPU

**Безопасность:**
- Доступ только для ID из `ALLOWED_USERS` (всем остальным — «Unauthorized access. Abandon ship!»)
- Внешние команды запускаются без `shell=True`, имена юнитов/контейнеров валидируются
- Для start/stop/restart сервисов используется ограниченный `sudo` (см. `sudoers.example`)

## Фразы Алана → события

| Событие | Фраза |
|---|---|
| Запуск бота | *Alan online. All systems operational.* |
| CPU перегрет | *Caution: processor load elevated.* / *Alert: processor overload.* |
| Высокая температура | *Warning: thermal readings above normal.* / *Core temperature critical.* |
| Мало RAM | *Alert: memory resources depleted. System stability at risk.* |
| Диск заполнен | *Warning: storage running low.* / *Alert: storage critically low.* |
| Сервис упал | *Warning: subsystem failure detected.* |
| Восстановление | *Anomaly resolved. Systems back online.* |
| Старт/стоп сервиса | *Service online. Ready.* / *Service offline. Standing by.* |

## Установка (на Arch Linux)

```bash
# 1. Положить проект (пример в /opt)
sudo mkdir -p /opt/cyclops-bot && sudo chown $USER /opt/cyclops-bot
cp -r ./* /opt/cyclops-bot/ && cd /opt/cyclops-bot

# 2. venv + зависимости
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 3. Конфиг
cp .env.example .env
nano .env   # вписать BOT_TOKEN, ALLOWED_USERS, WATCH_SERVICES, WATCH_PORTS

# 4. Запуск
python bot.py
```

### Получить нужные данные
- **BOT_TOKEN** — создай бота у [@BotFather](https://t.me/BotFather)
- **ALLOWED_USERS** — узнай свой Telegram ID у [@userinfobot](https://t.me/userinfobot)

### Температуры (Arch)
Для датчиков температуры поставь `lm_sensors`:
```bash
sudo pacman -S lm_sensors
sudo sensors-detect
```

## Управление сервисами через sudo
Чтобы кнопки start/stop/restart работали без пароля (но безопасно):
```bash
sudo visudo -f /etc/sudoers.d/cyclops-bot
# вставить и отредактировать содержимое sudoers.example
```
Если sudo не настроен — кнопки `status`/`is-active` всё равно работают без прав.

## Автозапуск через systemd
```bash
# Отредактируй пути/User в cyclops-bot.service, затем:
sudo cp cyclops-bot.service /etc/systemd/system/cyclops-bot.service
sudo systemctl daemon-reload
sudo systemctl enable --now cyclops-bot
journalctl -u cyclops-bot -f   # логи
```

## Команды бота
```
/start     приветствие и меню
/status    состояние систем
/top       топ процессов по CPU
/services  наблюдаемые systemd-сервисы
/docker    docker-контейнеры
/ports     проверка локалхостов (WATCH_PORTS)
/listen    все слушающие TCP-порты
/menu      главное меню
/help      справка
```

## Файлы проекта
| Файл | Назначение |
|---|---|
| `bot.py` | Точка входа, хэндлеры, кнопки, фоновый мониторинг |
| `monitor.py` | Сбор метрик (psutil), порты, форматирование |
| `services.py` | systemd / docker / запуск команд |
| `voice.py` | Фразы Алана по состояниям |
| `config.py` | Чтение `.env` |
| `cyclops-bot.service` | systemd-юнит для автозапуска |
| `sudoers.example` | Пример ограниченного sudo |

---
*Rig for silent running.* 🌊
