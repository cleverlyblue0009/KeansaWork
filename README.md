# AI Chart of Accounts & Semantic Account Mapping Platform

## Prerequisites

| Tool | Version |
|------|---------|
| Python | 3.12+ |
| Node.js | 18+ |
| PostgreSQL | 16 with pgvector extension |
| Redis | 7+ |

> **Shortcut:** If you have Docker, skip the manual setup and jump to [Run with Docker](#run-with-docker).

---

## Environment Setup

Copy the example env file and fill in your values:

```bash
cp .env.example .env
```

Key values to change in `.env`:

```env
GROQ_API_KEY=gsk_your-real-key-here
JWT_SECRET_KEY=any-long-random-string
```

Get a free Groq API key at https://console.groq.com

For **local** development (without Docker), also change the database/Redis hosts from `postgres`/`redis` to `localhost`:

```env
DATABASE_URL=postgresql+asyncpg://coa_admin:coa_secure_pass_2024@localhost:5432/coa_platform
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/1
CELERY_RESULT_BACKEND=redis://localhost:6379/2
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_PUBLIC_WS_URL=http://localhost:8000
```

---

## Backend (FastAPI)

### 1. Create a virtual environment

```bash
cd backend

python -m venv venv

# Windows
venv\Scripts\activate

# macOS / Linux
source venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Set up PostgreSQL

Create the database and enable the pgvector extension:

```sql
CREATE DATABASE coa_platform;
CREATE USER coa_admin WITH PASSWORD 'coa_secure_pass_2024';
GRANT ALL PRIVILEGES ON DATABASE coa_platform TO coa_admin;

-- Connect to coa_platform then run:
CREATE EXTENSION IF NOT EXISTS vector;
```

### 4. Run database migrations

```bash
# from the backend/ directory
alembic upgrade head
```

### 5. Start the API server

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

The API is now available at **http://localhost:8000**
Interactive docs: **http://localhost:8000/docs**

### 6. Start the Celery worker (separate terminal)

The Celery worker handles background tasks — file processing, AI embedding generation, and mapping jobs.

```bash
# Make sure the venv is still active
celery -A app.tasks worker --loglevel=info --concurrency=4
```

> Redis must be running before starting the Celery worker.

---

## Frontend (Next.js)

### 1. Install dependencies

```bash
cd frontend
npm install
```

### 2. Start the dev server

```bash
npm run dev
```

The app is now available at **http://localhost:3000**

### Build for production

```bash
npm run build
npm run start
```

---

## Run with Docker

The easiest way to run the full stack. Docker Compose starts PostgreSQL, Redis, runs Alembic migrations automatically, then starts the backend, Celery worker, and frontend.

### 1. Copy and configure env

```bash
cp .env.example .env
# Edit .env — at minimum set OPENAI_API_KEY and JWT_SECRET_KEY
```

### 2. Start everything

```bash
docker compose up --build
```

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| API Docs | http://localhost:8000/docs |

### Stop all services

```bash
docker compose down
```

### Stop and wipe all data (volumes)

```bash
docker compose down -v
```

---

## Project Structure

```
.
├── backend/
│   ├── app/
│   │   ├── agents/         # LangGraph AI mapping pipeline (4-agent graph)
│   │   ├── models/         # SQLAlchemy ORM models
│   │   ├── routers/        # FastAPI route handlers
│   │   ├── services/       # Business logic (mapping, embedding, RAG)
│   │   └── tasks/          # Celery background tasks
│   ├── alembic/            # Database migrations
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── app/            # Next.js App Router pages
│       ├── components/     # Shared UI components
│       ├── lib/            # API client, Socket.IO, utilities
│       └── store/          # Zustand state stores
├── docker-compose.yml
└── .env.example
```

---

## Common Issues

**`pgvector` extension not found**
Run `CREATE EXTENSION IF NOT EXISTS vector;` while connected to `coa_platform` as a superuser.

**`alembic upgrade head` fails with connection error**
Make sure `DATABASE_URL` in `.env` points to `localhost` (not `postgres`) for local runs.

**Celery worker can't connect to Redis**
Make sure Redis is running (`redis-server`) and `CELERY_BROKER_URL` in `.env` uses `localhost`.

**Groq errors / missing key**
The app works without a `GROQ_API_KEY` — file upload, parsing, and vector similarity search still work. LLM reasoning during mapping is skipped; the system falls back to cosine similarity only. Set the key to enable full AI mapping features. Get a free key at https://console.groq.com
