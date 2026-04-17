# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a web scraping and notification service that tracks movie updates for favorite actors from JavDB. It sends email notifications with new movie updates and integrates with n8n workflow automation.

**Tech Stack**: Python 3.11, FastAPI, PostgreSQL (asyncpg/Supabase), SQLAlchemy 2.0 (async), BeautifulSoup4

## Architecture

The repository contains **two separate applications** with different purposes:

### 1. Legacy App (`app/`)
- Simpler FastAPI app for n8n webhook integration
- Entry point: `main.py` with POST `/fetch/latest` endpoint
- Uses SQLite for deduplication (`service/push_store.py`)
- Synchronous request handling
- Key files: `api.py`, `service/aggregator.py`, `javdb/actor.py`, `javdb/movie.py`, `javdb/magnet.py`

### 2. FastAPI App (`fastapi_app/app/`) - Primary Application
- Full-featured service with scheduling, email, and PostgreSQL persistence
- Entry point: `main.py` with routes:
  - `POST /api/check-updates` - n8n integration endpoint
  - `POST /api/fetch/telegram` - Telegram Bot integration endpoint
  - `GET /run` - Scheduled execution (checks if it's time to send email)
  - `GET /run/force` - Confirmation page for manual execution
  - `POST /run/force/execute` - Force execute fetch + email immediately
  - `GET /`, `/health`, `/ping` - Health/status endpoints

## Key Architectural Patterns

### Repository Pattern (`repos/`)
Separates data access from business logic:
- `FavoriteRepo` - Access to `favorite_actors` table
- `PushedRepo` - Access to `pushed_movies` table with deduplication
- `TaskRunRepo` - Access to `task_runs` table

### Provider Pattern (`services/providers/`)
Abstract `Provider` base class for scraping sources:
- `JavDBProvider` - Main scraping implementation with anti-bot measures
- Implement `Provider` interface to add new sources

### Task-Based Processing
Uses `task_id` (from `task_runs` table) to:
- Track each execution run
- Group movies by the task that collected them
- Enable batch email sending per task
- Prevent duplicate emails via `emailed_at` timestamp
- Support intelligent pagination via `page_num` field

### Smart Pagination Optimization
Tracks the last page number where each actor was scraped:
- On next run, checks if first movie is new:
  - If new: Start from page 1
  - If not new: Resume from last `page_num` stored in database
- Reduces unnecessary API calls and bandwidth

## Development Commands

```bash
# Install dependencies
pip install -r fastapi_app/requirements.txt

# Run development server (with reload)
uvicorn app.main:app --reload --host 0.0.0.0 --port 7860

# Run production server
uvicorn app.main:app --host 0.0.0.0 --port 7860

# Docker
docker build -t javdb-update-checker .
docker run -p 7860:7860 --env-file .env javdb-update-checker

# Docker Compose (includes PostgreSQL)
cd fastapi_app
docker-compose up --build

# Database initialization
psql -U postgres -d n8n_updates -f fastapi_app/init_db.sql
psql -U postgres -d n8n_updates -f fastapi_app/migrations/add_page_num.sql
```

## Database Schema (`fastapi_app/init_db.sql`)

1. **`favorite_actors`** - Tracked actors (actor, urlid)
2. **`pushed_movies`** - Collected movies with metadata (code, actor, title, magnet, cover, release_date, source, task_id, page_num, pushed_at)
3. **`task_runs`** - Task tracking (created_at, emailed_at)

## Configuration (`fastapi_app/app/core/config.py`)

Key environment variables:
- `DATABASE_URL` - PostgreSQL connection string (asyncpg format)
- `DEBUG` - Enable SQL logging
- `SMTP_*` - SMTP email configuration
- `RESEND_API_KEY`, `EMAIL_FROM` - Resend API email service (fallback to SMTP)
- `SEND_MODE` - "FASTAPI" (send email) or "N8N" (webhook mode)
- `N8N_WEBHOOK_URL` - n8n webhook URL for SEND_MODE=N8N
- `SERVICE_API_KEY` - Optional shared key for API auth via `X-API-Key`
- `SCHEDULE_HOUR`, `SCHEDULE_MINUTE` - Email send time in JST
- `SCHEDULE_INTERVAL_DAYS` - Days between emails
- `FETCH_LIMIT` - Movies to fetch per run
- `MAX_PAGES` - Max pages to scrape per actor

## Anti-Bot Measures (`services/providers/javdb_provider.py`)

- Request throttling (3 second intervals between requests)
- Multiple domain fallback (see `app/config.py` DOMAINS list in legacy app)
- Comprehensive headers mimicking real browsers
- Cookie handling (over18=1)
- Cloudflare challenge detection

## Important Design Decisions

- **Async-first**: All database operations use SQLAlchemy async
- **Idempotency**: Task IDs prevent duplicate emails, INSERT ... ON CONFLICT IGNORE for deduplication
- **Graceful degradation**: Multiple domain fallback, SMTP fallback from Resend
- **Timezone**: JST (Asia/Tokyo) for scheduling, TIMESTAMPTZ for database storage
- **Connection pooling**: Configured for Supabase PgBouncer (prepared statements disabled in `db/database.py`)
- **Image processing**: Cover crop to 800x537 JPEG, placeholder fallback

## Email Templates (`fastapi_app/app/utils/templates/`)

- `email_template.html` - Main email HTML template
- `email_template.txt` - Plain text fallback

## Data Flow

1. Task creation (`task_id = last_success_id + 1`)
2. Load actors from `favorite_actors`
3. For each actor:
   - Check if first movie is new vs last scraped
   - Determine starting page (1 or last `page_num`)
   - Fetch pages up to `MAX_PAGES`
   - Check each movie against database (deduplication)
   - Fetch magnet link if new
   - Continue until `FETCH_LIMIT` reached
4. Batch insert movies with `task_id`
5. Query movies by `task_id`, send email, update `emailed_at`
