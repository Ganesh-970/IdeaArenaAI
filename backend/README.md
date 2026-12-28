# IdeaArena AI — Backend

FastAPI backend powering **IdeaArena AI**: structured rubric-based idea evaluation, Groq LLM integration, Cloudflare D1 persistence/caching (free plan, no inactivity pause), authentication, and India macroeconomic contextual evidence.

> [Back to main README](../README.md)

## Tech Stack

- **FastAPI** `0.162.0` & **Uvicorn** `0.54.0`
- **Pydantic** `2.14.3` for request validation
- **HTTPX** `0.28.1` for async Groq API requests and Cloudflare D1 REST API queries
- **Cloudflare D1** (serverless SQLite on the free plan — never pauses after inactivity)

## Setup & Run

```bash
python -m venv .venv
```

Activate your environment:
- **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install packages and start the API server:

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

- API base URL: `http://127.0.0.1:8000`
- Interactive Swagger docs: `http://127.0.0.1:8000/docs`

## Environment Variables

| Variable | Required | Purpose |
| :--- | :---: | :--- |
| `CLOUDFLARE_ACCOUNT_ID` | Yes | Cloudflare Account ID for D1 |
| `CLOUDFLARE_D1_DATABASE_ID` | Yes | Cloudflare D1 database UUID |
| `CLOUDFLARE_API_TOKEN` | Yes | Cloudflare API token scoped to `Account > D1 > Edit` |
| `GROQ_API_KEY` | Yes | Groq API key for `openai/gpt-oss-20b` (`ai_service.py`) |
| `IDEAARENA_SECRET_KEY` | Recommended | Signing key for auth tokens |
| `IDEAARENA_ADMIN_EMAIL` | Optional | Bootstraps an `ADMIN` user on startup |
| `IDEAARENA_ADMIN_PASSWORD` | Optional | Password for the bootstrapped admin user |
| `IDEAARENA_EMAIL_SCRIPT_URL` | Optional | Webhook endpoint for OTP password-reset emails |
| `IDEAARENA_EMAIL_SCRIPT_SECRET` | Optional | Shared secret sent with password-reset requests |

## Database Schema

Created automatically on startup in Cloudflare D1 (`main.py` via `d1_db.py`):

- `users` — registered accounts (`USER` / `ADMIN` roles)
- `evaluations` — SHA-256 cached evaluation JSON payloads (`scoring-v2`)
- `user_evaluations` — links users to their saved evaluation history
- `password_reset_codes` — hashed OTP reset codes with expiration timestamps

### Migrating Existing Data from Supabase

Use `scripts/migrate_supabase_to_d1.py` (read-only on Supabase, idempotent on D1):

```bash
pip install "psycopg[binary]"
python scripts/migrate_supabase_to_d1.py --from-postgres --backup supabase_backup.json
```

## Core Modules

| File | Responsibility |
| :--- | :--- |
| `main.py` | FastAPI app, CORS config, auth/RBAC, fixed-weight rubric scoring, caching, and API routes |
| `ai_service.py` | Async Groq client (`openai/gpt-oss-20b`), JSON extraction, cleanup, and validation |
| `agents.py` | 10 evaluator agent persona definitions across customer, market, finance, tech, and investor roles |
| `backend_addon/india_evidence_engine.py` | Industry detection & contextual evidence extraction from World Bank India + RBI DBIE CSVs |
| `backend_addon/india_data_engine.py` | Dataset reader & helper utilities |
| `backend_addon/hybrid_scoring.py` | Coverage-weighted AI + evidence hybrid scoring utility |

## API Endpoints

| Method | Path | Auth | Description |
| :---: | :--- | :---: | :--- |
| `GET` | `/` | Public | Root status response |
| `GET` | `/api/health` | Public | Health check |
| `POST` | `/api/auth/register` | Public | Register a `USER` account |
| `POST` | `/api/auth/login` | Public | Log in as a user |
| `POST` | `/api/auth/admin/login` | Public | Log in as an admin |
| `POST` | `/api/auth/password-reset/request` | Public | Request password-reset OTP |
| `POST` | `/api/auth/password-reset/verify` | Public | Verify password-reset OTP |
| `POST` | `/api/auth/password-reset/complete` | Public | Set new password after verification |
| `GET` | `/api/auth/me` | User | Fetch authenticated user profile |
| `GET` | `/api/auth/history` | User | List user's evaluation history |
| `POST` | `/api/evaluate` | User | Evaluate an idea using fixed-weight rubric + caching |
| `GET` | `/api/admin/overview` | Admin | Retrieve admin summary metrics |

## Evidence Datasets & Scripts

- `data/raw/world_bank_india/` — 29 World Bank World Development Indicators CSVs for India (`2000–2025`) with `manifest.json`
- `data/raw/rbi_dbie/` — RBI Database on Indian Economy (DBIE) CSV tables and `rbi_table_catalogue.json`
- `data/processed/` — `dataset_inventory.csv` and `dataset_summary.csv`
- `scripts/download_rbi_data.py` — downloads RBI DBIE tables
- `scripts/inspect_datasets.py` — inspects available datasets and summarizes coverage

> **Note:** National World Bank and RBI datasets provide macro context only—they do not establish product-level demand, willingness to pay, city-level market size, or competitor share.
