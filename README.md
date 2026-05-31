# Wattpad to Kindle Pipeline

This project runs a private Telegram-controlled pipeline that can:

- accept a Wattpad URL from your Telegram account
- ask for a chapter range
- crawl the requested range
- build an EPUB
- send the EPUB to your Kindle via email

The bot only accepts messages from the configured owner Telegram user ID.

> Use this only for content you own or are allowed to process and re-distribute.

## What is included

- `app/` - production app
- `scripts/` - manual test runners
- `tests/` - unit tests
- `Dockerfile` - container entrypoint for Hugging Face or similar runtimes

## Requirements

- Python 3.12+
- A Telegram bot token
- Your Telegram user ID
- A Kindle destination email address
- An SMTP sender account, for example Gmail with an App Password

## Setup

1. Copy the example environment file:

```bash
cp .env.example .env
```

2. Fill in the required values in `.env`:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_OWNER_USER_ID`
- `KINDLE_DESTINATION_EMAIL`
- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USERNAME`
- `SMTP_PASSWORD`

3. Leave the defaults for storage unless you want a custom path:

- `DATA_DIR=/tmp/wattpad_kindle_data`
- `DB_PATH=/tmp/wattpad_kindle_data/jobs.sqlite3`

## Run the app

Start the full production app:

```bash
python -m app.main
```

What it does:

- starts Telegram polling
- starts the background worker
- exposes a small health endpoint at `/health`

## Full pipeline flow

```text
Telegram message
  -> request flow
  -> job creation
  -> Wattpad crawl
  -> EPUB generation
  -> SMTP delivery to Kindle
  -> Telegram success/failure reply
```

## Manual test scripts

### 1. Telegram flow only

This tests the URL -> start chapter -> chapter count conversation without crawling:

```bash
python scripts/manual_telegram_flow.py
```

### 2. Real Telegram API

This polls the real Telegram Bot API and replies through the bot token you provide:

```bash
python scripts/manual_telegram_api.py
```

Use this to verify that your account can send updates to the bot and the bot can reply.

### 3. Wattpad -> EPUB

This uses the production crawl + EPUB pipeline and asks for:

- Wattpad URL
- starting chapter
- chapter count

```bash
python scripts/manual_wattpad_to_epub.py
```

It writes output into `manual_outputs/stage2/` by default.

## Testing stages

You can test the project in three stages:

1. Telegram message handling
2. URL + chapter range -> crawl -> EPUB
3. EPUB delivery by email to Kindle

This repo already includes separate manual scripts for stages 1 and 2.
Stage 3 can be tested after you configure SMTP and Kindle email in `.env`.

## Running tests

```bash
python -m unittest discover -s tests -v
```

## Docker

The Dockerfile is multi-stage:

- `builder` validates the application tree with `python -m compileall`
- `runtime` contains only the app code and starts the service

The container entrypoint is:

```bash
python -m app.main
```

So after setting environment variables, the app can run in Docker or on a Hugging Face Space container.

## Notes

- Keep the production bot process stopped when using `scripts/manual_telegram_api.py` with the same bot token.
- The database is SQLite and is used to store job state.
- Temporary EPUB files are written under `DATA_DIR` and cleaned up after delivery.
