<div align="center">

<img src="./assets/banner.jpg" alt="IdeaArena AI Banner" width="100%" />

# IdeaArena AI

**Multi-agent AI platform for evaluating business & product ideas with structured rubric scoring and evidence-backed macroeconomic context.**

[![Live Demo](https://img.shields.io/badge/Live_Demo-Vercel-100d0b?style=for-the-badge&logo=vercel&logoColor=F59E0B)](https://idea-arena-ai.vercel.app)
[![React](https://img.shields.io/badge/React-19-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-6-3178C6?style=for-the-badge&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.162-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Cloudflare D1](https://img.shields.io/badge/Cloudflare_D1-SQLite-F38020?style=for-the-badge&logo=cloudflare&logoColor=white)](https://developers.cloudflare.com/d1/)

<p>
  <a href="https://idea-arena-ai.vercel.app"><strong>Live App</strong></a> ·
  <a href="#features">Features</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#evaluation-rubric">Scoring Rubric</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#api-reference">API Reference</a>
</p>

</div>

---

## Product Demo (20s)

<div align="center">
  <a href="./assets/ideaarena-demo.mp4">
    <img src="./assets/ideaarena-demo.gif" alt="IdeaArena AI — 20-Second Animated Demo" width="100%" />
  </a>
  <p><sub><a href="./assets/ideaarena-demo.mp4"><strong>Watch / Download Full HD MP4 (1280×720 · 30fps · 20s)</strong></a></sub></p>
</div>

---

## Overview

**IdeaArena AI** helps founders, students, and product builders stress-test raw business or product concepts before committing time and capital. Submit an idea title and description, and the backend produces a structured JSON assessment scored deterministically across a fixed 7-criterion rubric — enriched with real macroeconomic context from World Bank India and RBI DBIE datasets rather than fabricated statistics.

It also includes user authentication, evaluation history, deterministic SHA-256 result caching, an admin overview endpoint, multilingual support (**English, Hindi, Tamil, Telugu**), and an installable Progressive Web App (PWA) interface.

---

## Features

- **Structured Rubric Scoring** — Scores ideas from `0–5` across 7 weighted criteria; final weighted score is calculated deterministically in Python (`backend/main.py`).
- **Evidence-Backed Context Engine** — Connects **29 World Bank India indicators (2000–2025)** and **RBI DBIE** macro datasets (`backend/backend_addon/india_evidence_engine.py`). Missing demand or city-level stats are explicitly flagged as evidence gaps instead of invented facts.
- **10 Evaluator Perspectives** — Defines 10 distinct reviewer personas (`backend/agents.py`) spanning customer, market, finance, tech, competition, and skeptical investor viewpoints.
- **Groq-Powered Structured JSON AI** — Calls `openai/gpt-oss-20b` via Groq (`backend/ai_service.py`) with JSON sanitization, repair, and validation.
- **Multilingual Experience** — Interface and AI-generated evaluation reports support **English**, **Hindi**, **Tamil**, and **Telugu**.
- **Auth, Roles & History** — Standard-library password hashing & signed tokens, `USER` / `ADMIN` role separation, OTP-based password reset via Apps Script webhook, and per-user evaluation history.
- **Smart Caching** — Normalized SHA-256 cache keys (`scoring-v2`) persisted in Cloudflare D1 to return instant results for repeated ideas.
- **Installable PWA Frontend** — Built with React 19, Vite 8, Tailwind CSS 4, Framer Motion, WebGL animated gradient effects, service worker (`sw.js`), and native install prompt support.

---

## Architecture

```mermaid
flowchart LR
    U["User Browser / PWA"] -->|"HTTPS / REST"| FE["Frontend (React 19 + Vite + Tailwind)"]
    FE -->|"VITE_API_URL"| BE["Backend API (FastAPI)"]
    BE -->|"Structured JSON Prompt"| AI["Groq API (openai/gpt-oss-20b)"]
    BE -->|"Auth, History & Cache"| DB[("Cloudflare D1 (SQLite)")]
    BE -->|"Contextual Macro Data"| EV["India Evidence Engine"]
    EV --> WB["World Bank WDI CSVs (29)"]
    EV --> RBI["RBI DBIE Datasets"]
```

---

## Evaluation Rubric

Every idea is scored `0–5` on each criterion, and Python computes the final weighted score:

| Criterion Key | Label | Weight |
| :--- | :--- | :---: |
| `problem_clarity` | Problem clarity | **15%** |
| `market_opportunity` | Market opportunity | **20%** |
| `customer_value` | Customer value | **15%** |
| `technical_feasibility` | Technical feasibility | **15%** |
| `business_model` | Business model | **15%** |
| `differentiation` | Competition and differentiation | **10%** |
| `scalability` | Scalability | **10%** |
| **Total** | | **100%** |

> Scoring scale: `0` not addressed · `1` extremely weak · `2` weak/underdeveloped · `3` plausible but needs validation · `4` strong · `5` exceptionally well-supported.

<details>
<summary><strong>View the 10 AI Evaluator Perspectives (<code>backend/agents.py</code>)</strong></summary>

<br />

| # | Agent | Role | Primary Focus |
| :-: | :--- | :--- | :--- |
| 1 | College Student | Student Customer | Affordability, usefulness, and convenience |
| 2 | Working Professional | Professional Customer | Time-saving, reliability, and daily routine fit |
| 3 | Budget Analyst | Value Evaluator | Pricing, hidden costs, and affordable alternatives |
| 4 | Premium Customer | Quality-focused Customer | Quality, trust, and user experience |
| 5 | Market Researcher | Market Expert | Market demand, customer segments, and trends |
| 6 | Marketing Strategist | Marketing Expert | Branding, positioning, and acquisition channels |
| 7 | Financial Analyst | Finance Expert | Revenue streams, costs, margins, and risks |
| 8 | Technology Expert | Technical Consultant | Feasibility, scalability, maintenance, and security |
| 9 | Competitor Analyst | Competition Expert | Existing alternatives, differentiation, and positioning |
| 10 | Skeptical Investor | Investment Evaluator | Investment risk, scalability, and business viability |

</details>

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 19, TypeScript 6, Vite 8, Tailwind CSS 4, Framer Motion, WebGL Shader Background, PWA (`sw.js`, `manifest.webmanifest`) |
| **Backend** | Python, FastAPI, Uvicorn, Pydantic v2, HTTPX, Cloudflare D1 (serverless SQLite) |
| **AI & Data** | Groq Chat Completions API (`openai/gpt-oss-20b`), World Bank WDI (29 India indicators, 2000–2025), RBI DBIE datasets |
| **Deployment** | Frontend hosted on [Vercel](https://idea-arena-ai.vercel.app) |

---

## Project Structure

```text
IdeaArenaAI/
├── assets/
│   └── banner.jpg                  # Repository hero & visual banner
├── backend/
│   ├── main.py                     # FastAPI app, auth, rubric scoring, caching & endpoints
│   ├── ai_service.py               # Groq API client & JSON response parser/repair
│   ├── agents.py                   # 10 evaluator agent persona definitions
│   ├── requirements.txt            # Python dependencies
│   ├── backend_addon/
│   │   ├── india_evidence_engine.py  # World Bank + RBI DBIE evidence collector
│   │   ├── india_data_engine.py      # Dataset loader & helper utilities
│   │   └── hybrid_scoring.py         # Coverage-weighted hybrid AI/evidence score helper
│   ├── data/
│   │   ├── raw/world_bank_india/   # 29 World Bank WDI CSVs + manifest.json
│   │   ├── raw/rbi_dbie/           # RBI DBIE CSV tables + catalogue JSON
│   │   └── processed/              # Dataset inventory & summary CSVs
│   ├── scripts/
│   │   ├── download_rbi_data.py    # RBI dataset download script
│   │   └── inspect_datasets.py     # Dataset inspection utility
│   └── README.md                   # Backend documentation
├── frontend/
│   ├── src/
│   │   ├── App.tsx                 # Main application UI & API integration
│   │   ├── components/             # EyeTracking, AnimatedGradient, WebGLErrorBoundary
│   │   └── lib/utils.ts            # Classname & UI utilities
│   ├── public/                     # PWA manifest, service worker & icons
│   ├── package.json                # Frontend scripts & dependencies
│   ├── vite.config.ts              # Vite + Tailwind v4 configuration
│   └── README.md                   # Frontend documentation
└── README.md
```

---

## Quick Start

### Prerequisites

- **Python 3.11+**
- **Node.js 20+** and `npm`
- **Cloudflare D1** free-plan database (account ID, database ID, and API token)
- **Groq API key**

### 1. Backend Setup

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:
- **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **macOS / Linux:** `source .venv/bin/activate`

Install dependencies and run the server:

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Backend runs at `http://127.0.0.1:8000` (interactive OpenAPI docs at `http://127.0.0.1:8000/docs`).

See [`backend/README.md`](./backend/README.md) for full details on environment variables, database tables, and dataset scripts.

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Frontend runs at `http://localhost:5173`. See [`frontend/README.md`](./frontend/README.md) for build, lint, and PWA details.

---

## Environment Variables

### Backend

| Variable | Required | Description |
| :--- | :---: | :--- |
| `CLOUDFLARE_ACCOUNT_ID` | Yes | Cloudflare Account ID for D1 |
| `CLOUDFLARE_D1_DATABASE_ID` | Yes | Cloudflare D1 database UUID |
| `CLOUDFLARE_API_TOKEN` | Yes | Cloudflare API token with `Account > D1 > Edit` |
| `GROQ_API_KEY` | Yes | API key for Groq Chat Completions (`openai/gpt-oss-20b`) |
| `IDEAARENA_SECRET_KEY` | Recommended | Secret key for signing auth tokens |
| `IDEAARENA_ADMIN_EMAIL` | Optional | Bootstraps an `ADMIN` account on startup |
| `IDEAARENA_ADMIN_PASSWORD` | Optional | Password paired with `IDEAARENA_ADMIN_EMAIL` |
| `IDEAARENA_EMAIL_SCRIPT_URL` | Optional | Webhook URL for sending OTP password-reset emails |
| `IDEAARENA_EMAIL_SCRIPT_SECRET` | Optional | Shared secret for the password-reset email webhook |

### Frontend

| Variable | Default | Description |
| :--- | :--- | :--- |
| `VITE_API_URL` | `http://127.0.0.1:8000` | Base URL for the FastAPI backend |

---

## API Reference

| Method | Endpoint | Auth | Description |
| :---: | :--- | :---: | :--- |
| `GET` | `/` | Public | Service status & welcome message |
| `GET` | `/api/health` | Public | Health check & scoring metadata |
| `POST` | `/api/auth/register` | Public | Register a new `USER` account |
| `POST` | `/api/auth/login` | Public | Sign in and obtain an access token |
| `POST` | `/api/auth/admin/login` | Public | Admin sign-in endpoint |
| `POST` | `/api/auth/password-reset/request` | Public | Request an OTP password-reset code |
| `POST` | `/api/auth/password-reset/verify` | Public | Verify a password-reset OTP code |
| `POST` | `/api/auth/password-reset/complete` | Public | Complete password reset |
| `GET` | `/api/auth/me` | User | Get current authenticated user profile |
| `GET` | `/api/auth/history` | User | Fetch current user's past evaluations |
| `POST` | `/api/evaluate` | User | Evaluate an idea (cached via SHA-256) |
| `GET` | `/api/admin/overview` | Admin | Platform-wide admin overview metrics |

---

## Data Note

The bundled World Bank India (2000–2025) and RBI DBIE datasets provide **national macroeconomic context** (e.g., GDP, population, internet penetration, financial indicators). They are **not** direct proof of product-specific demand, willingness to pay, city-level market size, or competitor share—those are explicitly surfaced as assumptions and evidence gaps.

---

<div align="center">

Built by **[Ganesh-970](https://github.com/Ganesh-970)** · Live at **[idea-arena-ai.vercel.app](https://idea-arena-ai.vercel.app)**

</div>
