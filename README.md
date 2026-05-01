# lecture-bot

Telegram-бот, который раз в день в 11:00 присылает шпаргалки по новым лекциям из `~/Desktop/лекции/`.

ТЗ и контекст: `/Users/evgenijv/projects CODEX/лекция/`.

## Установка

```bash
cd ~/projects/lecture-bot
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

mkdir -p ~/.bot_state
chmod 700 ~/.bot_state
cp .env.example ~/.bot_state/.env
chmod 600 ~/.bot_state/.env
# отредактировать ~/.bot_state/.env, вставить токены
```

## Регистрация Telegram-бота

1. Открыть `@BotFather` в Telegram → `/newbot` → получить токен.
2. `@userinfobot` → скопировать свой `id`.
3. Вписать в `~/.bot_state/.env`:
   - `TELEGRAM_BOT_TOKEN=...`
   - `TG_OWNER_ID=...`
4. `ANTHROPIC_API_KEY=...` — ключ из Anthropic Console.

## Bootstrap

При первом запуске пометить уже существующие лекции как обработанные (без рассылки):

```bash
source .venv/bin/activate
python lecture_digest.py --bootstrap
```

## Запуск через launchd

```bash
bash scripts/install.sh
```

Установит:
- `com.evgenij.lecture-digest` — запускается в 11:00 каждый день
- `com.evgenij.lecture-bot` — фоновый процесс для команд

Снять с автозапуска:

```bash
bash scripts/uninstall.sh
```

Статус:

```bash
bash scripts/status.sh
```

## Команды бота

- `/start` — старт
- `/last` — последняя шпаргалка
- `/all` — индекс всех шпаргалок
- `/find <тема>` — поиск по шпаргалкам
- `/redo <дата|all>` — пересобрать шпаргалку
- `/help` — список команд

## Тестовое сообщение

Полный набор шпаргалок по уже прошедшим урокам:

```bash
python lecture_digest.py --test-message --include-all-existing
```

Короткая проверка канала:

```bash
python lecture_digest.py --test-message
```

## Тесты

```bash
pytest tests/
```
