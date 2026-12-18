# Шахматный тренер (Chess Trainer)

Полнофункциональный локальный веб-сервис для игры в шахматы и обучения, вдохновлённый основным функционалом chess.com. Рассчитан на личное использование: без аккаунтов, рекламы и внешних сервисов.

## Возможности

- **Игра**
  - против Stockfish (уровни 1–10) или встроенного Python-движка (автоматический резерв);
  - локальная игра на одном устройстве;
  - приватные онлайн-комнаты по коду/ссылке (WebSocket, переподключение, рематч);
  - полные правила (`python-chess`): рокировка, взятие на проходе, превращение, мат, пат, недостаток материала, правило 50/75 ходов, повторения;
  - часы с инкрементом, флаг, сдача, ничья по соглашению и по заявлению;
  - история ходов рядом с доской, оценка движка и **сила каждого хода** (вживую в тренировочных режимах и для своих ходов в онлайн-комнатах), стрелка лучшего хода (отключается в настройках и быстрым переключателем в партии/анализе), звуки, темы доски;
  - **комментарии тренера к каждому своему ходу** по трём критериям (сила хода, перспективы, ключевая идея) через DeepSeek API;
  - **озвучка комментариев** через отдельный сервис `tts_service` (edge-tts), с автоозвучкой и кнопкой повтора.
- **Анализ и обзор партии**
  - свободный анализ, загрузка PGN/FEN, экспорт PGN;
  - оценка позиции, несколько линий движка (multipv), стрелка лучшего хода;
  - обзор партии в фоне с прогрессом: потеря в сантипешках, классификация ходов (`best`, `excellent`, `good`, `inaccuracy`, `mistake`, `blunder`), точность обоих игроков, график оценки, распознавание дебюта;
  - комментарии тренера и их озвучка при выборе хода в разборе партии.
- **Обучение**
  - 30 тактических задач (маты, вилки, связки, превращения, защита), подсказки, решение, стрик и рейтинг;
  - 12 интерактивных уроков в 4 главах (основы, тактика, эндшпили, дебютная стратегия);
  - 21 дебют с идеями, ловушками и тренажёром «угадай ход»;
  - 7 эндшпильных тренажёров против движка (KQ vs K, KR vs K, два слона, пешка, Лусена, ферзь против пешки, две пешки).
- **Прочее**
  - история партий, PGN-импорт/экспорт, удаление, повтор;
  - дашборд со статистикой;
  - настройки (язык RU/EN, ник, тема доски, звук, координаты, подсветка ходов, параметры движка, путь к Stockfish, API-ключ DeepSeek, комментарии и озвучка);
  - двуязычный интерфейс RU/EN; собственные SVG-фигуры и звуки WebAudio без внешних CDN;
  - адаптивная мобильная вёрстка: одноколоночные раскладки, увеличенные области нажатия, карточки истории партий вместо широкой таблицы, безопасные отступы под вырезы экрана (safe-area), нижняя шторка модальных окон и масштабирование полей ввода без автозума на iOS.

Старый pygame-прототип (`game.py`, `models.py`, `settings.py`, `img/`) сохранён без изменений.

## Технологии

- Backend: Python 3.12, FastAPI, SQLite (стандартный `sqlite3`), `python-chess`, Stockfish через UCI (`chess.engine`), встроенный negamax/alpha-beta движок, DeepSeek API (комментарии тренера).
- TTS-сервис: отдельный FastAPI-микросервис `tts_service/` на `edge-tts` (порт 8010), проксируется основным backend.
- Frontend: React + TypeScript + Vite, `chess.js`, собственный компонент доски, CSS-темы.
- Тесты: `pytest` (backend + WebSocket), `vitest` (frontend-утилиты), браузерный E2E-смоук на Playwright/Edge.

## Быстрый запуск

Зависимости уже установлены в `venv/` и `frontend/node_modules/`, а frontend собран в `frontend/dist/`.

```powershell
# из корня проекта C:\dev\chess
.\scripts\run.ps1
```

Откройте http://127.0.0.1:8000.

Полезные параметры:

```powershell
.\scripts\run.ps1 -Port 8001
.\scripts\run.ps1 -Rebuild      # пересобрать frontend перед запуском
.\scripts\run.ps1 -Reload       # uvicorn --reload для разработки
.\scripts\run.ps1 -TtsPort 8011 # другой порт сервиса озвучки
.\scripts\run.ps1 -NoTts        # запустить без сервиса озвучки
```

`run.ps1` автоматически поднимает рядом микросервис озвучки `tts_service` (edge-tts) и передаёт backend адрес через `TTS_SERVICE_URL`. Для озвучки установите зависимости сервиса (в `venv/`):

```powershell
C:\dev\chess\venv\Scripts\python.exe -m pip install -r tts_service\requirements.txt
```

Если сервис озвучки не запущен, приложение продолжает работать: текстовые комментарии тренера доступны, голос молча отключается.

### Тренер (DeepSeek) и озвучка

1. Откройте «Настройки» → карточка «Тренер и озвучка».
2. Вставьте API-ключ DeepSeek (получается на platform.deepseek.com) и сохраните настройки. Ключ хранится локально в SQLite и не возвращается через API (в ответах только флаг `deepseek_api_key_set`).
3. При желании отключите комментарии или озвучку чекбоксами; там же отображается статус TTS-сервиса.
4. Во время партии (бот, локальная игра, онлайн-комната — для своих ходов) и при разборе партии панель тренера показывает три критерия: **сила хода**, **перспективы**, **ключевая идея**. Кнопка «Озвучить» повторяет комментарий голосом.

Без ключа или при недоступности DeepSeek показывается локальный комментарий, построенный по данным движка (с пометкой об этом). Ответы DeepSeek кэшируются в таблице `coach_cache`.

Облачный edge-tts требует доступа в интернет; озвучка по умолчанию: `ru-RU-DmitryNeural` для русского и `en-US-GuyNeural` для английского. При подвисании голоса сервис быстро переключается на резервный (`ru-RU-SvetlanaNeural`, `en-US-AriaNeural`, `en-GB-RyanNeural`) и кэширует готовый mp3.

Озвучка работает по принципу «последний ход важнее»: при новом ходе старая фраза останавливается, и сразу запускается озвучка нового комментария. Темп речи ускорен (`TTS_RATE=+35%` для edge-tts, `rate=1.35` для голоса браузера), а для озвучки берётся сжатый текст — по первому предложению каждого из трёх критериев (до 130 символов), тогда как на экране комментарий отображается полностью. Если TTS-сервис не ответил вовремя или недоступен, а в браузере есть системный голос для выбранного языка, озвучка автоматически переключается на `speechSynthesis` браузера.

Если в настройках «Сервис озвучки: недоступен»:

1. В Docker пересоберите образы после обновления: `docker compose up -d --build`.
2. Проверьте, что оба сервиса healthy: `docker compose ps` (должны быть `chess` и `tts`).
3. Посмотрите логи TTS-сервиса: `docker compose logs tts`.
4. Нажмите «Обновить статус» и «Проверить озвучку» в настройках. Контейнеру `tts` нужен исходящий доступ в интернет к сервису edge-tts.
5. При локальном запуске без `scripts/run.ps1` поднимите микросервис отдельно: `venv\Scripts\python.exe -m uvicorn tts_service.app:app --host 127.0.0.1 --port 8010` и задайте `TTS_SERVICE_URL=http://127.0.0.1:8010`.

### Docker Compose

Требуется Docker Engine / Docker Desktop с Compose v2. Образ собирается в два этапа: Node 22 собирает frontend, затем Python 3.12 (slim) с Stockfish из репозитория Debian запускает FastAPI и раздаёт готовый SPA.

```powershell
# сборка и запуск в фоне
docker compose up -d --build

# проверка состояния и логов
docker compose ps
docker compose logs -f chess

# открыть приложение
# http://127.0.0.1:8000
```

Остановка и управление данными:

```powershell
docker compose down          # остановить; база сохраняется в volume chess_data
docker compose down -v       # остановить и удалить volume с базой SQLite
```

Порт и адрес публикации настраиваются переменными `CHESS_PORT` и `CHESS_BIND` (можно задать в `.env` или в окружении):

```powershell
$env:CHESS_PORT = "8080"
$env:CHESS_BIND = "127.0.0.1"
docker compose up -d --build

# доступ из локальной сети (онлайн-комнаты для других устройств)
$env:CHESS_BIND = "0.0.0.0"
docker compose up -d
```

Особенности контейнера:
- SQLite хранится в именованном volume `chess_data` (`/data/chess.db`), поэтому переживает пересоздание контейнера;
- внутри образа установлен Stockfish из Debian (`/usr/local/bin/stockfish`), путь передаётся через `STOCKFISH_PATH`; при его отсутствии работает встроенный Python-движок;
- приложение запускается от непривилегированного пользователя `chess`, есть healthcheck по `/api/health` и `restart: unless-stopped`;
- если нужен Stockfish именно версии 19, как в `tools/stockfish/stockfish.exe`, используйте локальный запуск через `scripts/run.ps1` или смонтируйте Linux-бинарник и укажите путь в настройках;
- сервис `tts` (микросервис озвучки edge-tts) собирается из `tts_service/Dockerfile`, кэширует mp3 в volume `chess_tts_cache`, а основной сервис `chess` обращается к нему по `TTS_SERVICE_URL=http://tts:8010`.
- для сборки используются `Dockerfile`, `docker-compose.yml`, `requirements-server.txt` и `.dockerignore`.

### Ручной запуск

```powershell
# backend (Python 3.12)
C:\dev\chess\venv\Scripts\python.exe -m pip install -r requirements.txt
C:\dev\chess\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# frontend (для разработки, второй терминал)
cd frontend
npm install
npm run dev        # http://127.0.0.1:5173 с proxy /api и /ws на :8000

# production-сборка (FastAPI раздаёт frontend/dist)
npm run build
```

### Stockfish

Официальный Stockfish 19 для Windows уже установлен в `tools/stockfish/stockfish.exe`. При необходимости переустановки:

```powershell
C:\dev\chess\venv\Scripts\python.exe scripts\install_stockfish.py --force
```

Движок ищется в следующем порядке: поле `Stockfish path` в настройках → переменная `STOCKFISH_PATH` → `tools/stockfish/stockfish.exe` → `PATH`. Если Stockfish не найден, сервис автоматически использует встроенный Python-движок; интерфейс явно помечает такую оценку как приблизительную. **Для качественного обзора партий рекомендуется Stockfish.**

### Переменные окружения

Скопируйте `.env.example` в `.env` при необходимости:

- `STOCKFISH_PATH` — путь к исполняемому файлу Stockfish;
- `CHESS_DB_PATH` — путь к файлу SQLite (по умолчанию `data/chess.db`);
- `CHESS_DATA_DIR` — каталог данных;
- `TTS_SERVICE_URL` — адрес микросервиса озвучки (по умолчанию `http://127.0.0.1:8010`);
- `TTS_PORT` — локальный порт TTS-сервиса для `scripts/run.ps1`;
- `TTS_TIMEOUT_SECONDS` — максимальное ожидание ответа синтеза в основном backend (по умолчанию 60);
- `TTS_RATE` — скорость речи edge-tts (по умолчанию `+35%`);
- `DEEPSEEK_API_BASE_URL`, `DEEPSEEK_MODEL` — опциональные переопределения DeepSeek (ключ задаётся в настройках приложения).

База и таблицы создаются автоматически при первом запуске.

## Онлайн-комната

1. «Играть» → «Онлайн-комната» → «Создать комнату».
2. Отправьте другу ссылку `/room/КОД` или код комнаты.
3. Второй игрок открывает ссылку, вводит имя и нажимает «Войти в игру» — партия начинается сразу.
4. Доступны часы, ничья (предложение/принятие/отклонение), заявление ничьей по правилам, сдача и рематч с обменом цветами. При разрыве соединения используется автоматическое переподключение по токену.

Комнаты живут в памяти процесса и рассчитаны на личное использование (локально, в LAN или на собственном сервере с пробросом порта/туннелем). История завершённых онлайн-партий сохраняется в SQLite.

## API (кратко)

- `GET /api/health`, `GET /api/engine/status`, `POST /api/engine/eval`, `POST /api/engine/move-quality`
- `POST /api/coach/commentary`, `POST /api/coach/test`
- `POST /api/tts/speak`, `GET /api/tts/status` (TTS-микросервис: `GET /health`, `POST /synthesize`, `GET /voices`)
- `GET/PUT /api/settings`, `POST /api/settings/reset-progress`, `GET /api/stats`
- `POST/GET /api/games`, `GET /api/games/{id}`, `POST /api/games/{id}/move|resign|draw|claim-draw|undo`, `GET /api/games/{id}/pgn`, `DELETE /api/games/{id}`, `POST /api/import/pgn`
- `POST /api/analysis/review`, `GET /api/analysis/jobs/{job_id}`
- `GET /api/puzzles`, `/api/puzzles/daily`, `/api/puzzles/{id}`, `POST /api/puzzles/{id}/move`, `/hint`, `/solution`
- `GET /api/lessons`, `/api/lessons/{id}`, `POST /api/lessons/{id}/check|reset`
- `GET /api/openings`, `/api/openings/{id}`, `POST /api/openings/identify`, `/api/openings/{id}/check`
- `GET /api/endgames`, `/api/endgames/{id}`, `POST /api/endgames/{id}/start`
- `POST /api/rooms`, `GET /api/rooms/{code}`, `WS /ws/rooms/{code}`

Интерактивная документация: http://127.0.0.1:8000/docs.

## Тесты и проверка

```powershell
# backend: правила, контент, движок, анализ, REST, WebSocket-комнаты
C:\dev\chess\venv\Scripts\python.exe -m pytest

# frontend: type-check, production-сборка, unit-тесты утилит
cd frontend
npm run build
npm test

# стиль Python
C:\dev\chess\venv\Scripts\python.exe -m flake8 app tests scripts
```

Браузерный смоук-тест проверял: партию с ботом с живой оценкой и силой ходов, решение задачи, шаг урока, тренажёр дебюта, свободный анализ, обзор партии с точностью/графиком, эндшпиль, историю, настройки и онлайн-комнату в двух вкладках.

## Структура проекта

```
app/
  main.py              FastAPI, раздача SPA, обработка ошибок
  config.py            пути, .env, поиск Stockfish
  db.py                SQLite-схема и настройки
  schemas.py           Pydantic-схемы
  errors.py
  routers/             system, games, learning, analysis, rooms
  services/            rules, clocks(game lifecycle), engine, builtin_engine,
                       analysis, games, puzzles, lessons, openings, endgames, rooms,
                       coach (DeepSeek), tts (клиент микросервиса озвучки)
  data/                openings.json, puzzles.json, lessons.json, endgames.json
tts_service/           отдельный FastAPI-микросервис озвучки (edge-tts, порт 8010)
frontend/
  src/components/      Board, Piece, MoveList, EvalBar, Clock, Modal, Layout
  src/pages/           Home, Play, Room, Analysis, Puzzles, Learn, Lesson,
                       Openings, Endgames, History, Settings
  src/i18n.tsx         словари RU/EN
scripts/
  install_stockfish.py загрузка официального релиза Stockfish
  run.ps1              запуск production-сборки
tests/                 pytest + WebSocket тесты
Dockerfile             multi-stage сборка (Node frontend + Python/Stockfish)
docker-compose.yml     запуск сервиса, volume /data, healthcheck
requirements-server.txt зависимости только для runtime в контейнере
```

## CI/CD (GitHub Actions)

- `.github/workflows/ci.yml` — тесты backend (`pytest`, `flake8`), сборка и тесты frontend (`npm run build`, `npm test`), сборка Docker-образов `chess-trainer` и `chess-tts`; запускается при push в `main`/`master` и переиспользуется в PR-пайплайне.
- `.github/workflows/deploy-pr.yml` — деплой на каждый PR (`opened`, `synchronize`, `reopened`): сначала выполняются все проверки CI, затем исходники PR по rsync отправляются на сервер и там выполняется `docker compose up -d --build --remove-orphans` с проверкой `/api/health`. Для PR из форков деплой пропускается (секреты недоступны); деплои выполняются последовательно (concurrency `deploy-preview`). Используется окружение GitHub `preview`.

### Требования к серверу

- Linux-сервер с Docker Engine и Docker Compose v2, `rsync` (если его нет, пайплайн установит его через `apt-get`/`dnf`/`yum`/`apk`), `curl`, SSH-доступом под `root` по паролю (в `sshd_config`: `PermitRootLogin yes`, `PasswordAuthentication yes`).
- Каталог деплоя (по умолчанию `/opt/chess`) должен существовать и быть доступен на запись `root`; данные и `.env` на сервере не перезаписываются при синхронизации.
- Если приложение должно быть доступно снаружи, настройте `CHESS_BIND=0.0.0.0` и проброс порта/обратный прокси.

### Секреты GitHub (Settings → Secrets and variables → Actions)

Обязательные:

| Секрет | Назначение |
| --- | --- |
| `DEPLOY_HOST` | IP или домен сервера для SSH-деплоя |
| `DEPLOY_SSH_PASSWORD` | Пароль `root` на сервере (используется через `sshpass`) |

Необязательные (есть значения по умолчанию):

| Секрет | По умолчанию | Назначение |
| --- | --- | --- |
| `DEPLOY_PORT` | `22` | Порт SSH |
| `DEPLOY_PATH` | `/opt/chess` | Каталог проекта на сервере |
| `CHESS_PORT` | `8000` | Публикуемый порт приложения (и порт для health-check) |
| `CHESS_BIND` | `127.0.0.1` | Адрес привязки порта (`0.0.0.0` — для доступа извне) |

Секреты можно добавить как на уровне репозитория, так и в окружение `preview`. Деплой выполняется от имени `root`, поэтому на сервере должен быть разрешён вход `root` по паролю.

Если шаг `Configure SSH` сообщает `no SSH banner received`, значит порт отвечает на TCP, но сервер не присылает SSH-баннер: это проблема на стороне сервера/провайдера (VPS остановлен или заморожен, блокировка firewall/DDoS-защитой), а не пароля.

## Ограничения

- Воспроизводится основной функционал chess.com, но не копируются его проприетарный дизайн, тексты и закрытые библиотеки; весь контент и UI оригинальные.
- Библиотеки задач/уроков/дебютов — курируемые наборы, а не полный объём chess.com; формат JSON расширяемый.
- Классификация ходов включает 6 категорий; «brilliant» не выделяется.
- Онлайн-режим не содержит аккаунтов, рейтинга, матчмейкинга и античита — это инструмент для личных партий по приглашению.
- Встроенный резервный движок заметно слабее Stockfish и подходит только для базовой игры/анализа.
- Комментарии тренера требуют API-ключ DeepSeek и доступа в интернет; без них используется упрощённый локальный комментарий по оценке движка.
- Озвучка использует облачные голоса edge-tts и требует доступа в интернет; без сети текст комментариев остаётся доступен.
