<div align="center">

<img src="https://readme-typing-svg.herokuapp.com?font=Fira+Code&weight=700&size=28&pause=1000&color=4FC3F7&center=true&vCenter=true&width=700&lines=🚁+DroneGuard;Rule-Based+Drone+Security+Analysis;Built+with+FastAPI+%2B+Streamlit" alt="Typing SVG" />

<br/>

[![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=for-the-badge&logo=fastapi)](https://fastapi.tiangolo.com/)
[![Pydantic](https://img.shields.io/badge/Pydantic-E92063?style=for-the-badge&logo=pydantic&logoColor=white)](https://docs.pydantic.dev/)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://sqlite.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Gemini](https://img.shields.io/badge/Gemini_(optional)-4285F4?style=for-the-badge&logo=googlegemini&logoColor=white)](https://ai.google.dev/)
[![Pytest](https://img.shields.io/badge/Pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)](https://pytest.org/)

<br/>

> **DroneGuard** is a security-analysis prototype for a monitored property —
> turning simulated drone frame descriptions into observations, context, deterministic alerts
> and a searchable history, with an optional Gemini analyst on top.

<br/>

[✨ Features](#-features) • [🏗 Architecture](#-architecture) • [🧩 Modules](#-modules) • [⚙ Setup](#-installation) • [🔌 API](#-api-examples) • [🔐 Auth](#-api-authentication) • [🚀 Deployment](#-deployment-preparation) • [⚠ Limitations](#-known-limitations) • [🔮 Roadmap](#-roadmap)

</div>

---

> ⚠️ **Prototype notice:** The simulator processes **text descriptions, not image frames**.
> DroneGuard does **not** perform computer-vision detection or real-world person/vehicle identification.

---

## 💡 The Problem

Monitoring a property with drones is hard to reason about:

- 🔴 Raw frames and telemetry pile up with no structure
- 🔴 The same person or vehicle shows up repeatedly with no memory between sightings
- 🔴 Alert logic is often opaque, so it is hard to trust or test
- 🔴 Past activity is hard to search by object, description, place or time

**DroneGuard turns this into a clear, testable pipeline: simulate → analyze → correlate → alert → store → explore.**

---

## ✨ Features

| Module | What it does |
|--------|-------------|
| 🎬 **Scenario Simulator** | Emits validated frame descriptions + telemetry for six scenarios |
| 🔍 **Rule-Based Analyzer** | Extracts objects, activities and locations from text descriptions |
| 🧠 **Contextual Agent** | Groups observations into in-memory events and tracks sighting history |
| 🚨 **Alert Engine** | Three deterministic rules: loitering, restricted-zone entry, repeated vehicle |
| 🗄 **SQLite Persistence** | Frames, telemetry, observations, events and alerts survive restarts |
| 🔌 **FastAPI Backend** | Validated REST API with Swagger docs and optional API-key auth |
| 📊 **Streamlit Dashboard** | Metrics, alerts, search, pipeline view, UTC timeline, property layout and object-tracking explorer |
| ✨ **Gemini Analyst** | Optional summaries and Q&A over retrieved records — never changes alerts |

---

## 🚨 Alert Rules

The alert engine is fully deterministic. Gemini can explain alerts but can never create, suppress or change them.

```
Inputs  ──▶  Observations · Contextual events · Sighting history
Rules   ──▶  Loitering  |  Restricted-zone entry  |  Repeated vehicle sighting
Output  ──▶  🟢 Low   |   🟡 Medium   |   🔴 High  severity alerts
```

| Rule | Triggers when | Example |
|------|---------------|---------|
| 🚷 **Restricted zone** | An object enters a restricted area | "A person enters the restricted zone." |
| ⏱ **Loitering** | The same object lingers across samples | Duration = span between sample timestamps |
| 🚚 **Repeated vehicle** | The same vehicle is seen again | Low-severity `repeated_vehicle_sighting` |

> Loitering duration is the span between sample timestamps, not proof of uninterrupted presence.

---

## 🏗 Architecture

```
┌─────────────────────────────────────┐
│     Streamlit Dashboard (Python)    │
│  app.py · components/ · api_client  │
│                          ┆          │
│            gemini_analyst.py (opt.) │
└──────────────┬──────────────────────┘
               │ HTTP · X-API-Key
               ▼
┌─────────────────────────────────────┐
│          FastAPI Backend            │
│              main.py                │
│                                     │
│  ┌───────────────────────────────┐  │
│  │      Analysis Pipeline        │  │
│  │                               │  │
│  │  simulator.py                 │  │
│  │       ▼                       │  │
│  │  analyzer.py                  │  │
│  │       ▼                       │  │
│  │  agent.py                     │  │
│  │       ▼                       │  │
│  │  alert_engine.py              │  │
│  └───────────────────────────────┘  │
│                                     │
│  ┌───────────────────────────────┐  │
│  │      Data & State             │  │
│  │                               │  │
│  │  schemas.py  (validation)     │  │
│  │  session_manager.py (memory)  │  │
│  │  models.py ▶ database.py      │  │
│  │              (SQLAlchemy +    │  │
│  │               SQLite)         │  │
│  └───────────────────────────────┘  │
└─────────────────────────────────────┘
```

The dashboard talks to the backend **only over HTTP** — it never imports backend internals or opens the database.

---

## 🛠 Tech Stack

```
🖥  Backend       →  Python · FastAPI · Pydantic
🗄  Database      →  SQLAlchemy · SQLite
📊 Dashboard     →  Streamlit
✨ Optional AI   →  Google Gen AI SDK (Gemini)
🧪 Testing       →  Pytest · HTTPX
```

---

## 🧩 Modules

### Backend

| File | Role |
|------|------|
| `backend/config.py` | Loads database, logging and optional Gemini settings from environment variables and `.env` |
| `backend/database.py` | SQLAlchemy engine/session factory with explicit table initialization |
| `backend/models.py` | Drone, frame, telemetry, observation, security event and alert models |
| `backend/simulator.py` | Emits validated frame descriptions + telemetry for six scenarios. API runs use fresh UTC timestamps and session-scoped frame IDs; direct calls stay repeatable for tests |
| `backend/analyzer.py` | Extracts rule-based observations from descriptions |
| `backend/agent.py` | Groups observations into in-memory contextual events |
| `backend/alert_engine.py` | Evaluates loitering, restricted-zone and repeated-vehicle rules |
| `backend/main.py` | Connects all modules through FastAPI |
| `backend/schemas.py` | Validated API requests and responses |
| `backend/session_manager.py` | Keeps agent and alert state for the current simulation session |

### Dashboard

| File | Role |
|------|------|
| `dashboard/app.py` | Streamlit interface |
| `dashboard/api_client.py` | HTTP communication with FastAPI |
| `dashboard/components/` | Reusable metric, alert, search and AI views, plus the visual processing pipeline, UTC timeline, property layout and object-tracking explorer |
| `dashboard/gemini_analyst.py` | Optional summaries of retrieved API records via Google's Gen AI SDK |

### Tests

`tests/` covers unit behavior, SQLite persistence and API integration.

---

## 💾 What Persists

| Data | Survives restart? |
|------|:-----------------:|
| Frames, telemetry, observations, events, alerts (SQLite) | ✅ Yes |
| Active agent memory | ❌ No |
| Alert deduplication state | ❌ No |

A restart starts a fresh in-memory session while stored records remain.

---

## ⚙ Installation

### Prerequisites
- Python 3.10+
- PowerShell (commands below) — adapt for other shells

### 1. Setup (PowerShell)
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```
If using the workspace's existing virtual environment, activate it with `.\venv\Scripts\Activate.ps1` instead.

### 2. Run the API
```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn backend.main:app --reload
```
Swagger UI: **http://127.0.0.1:8000/docs**
The server uses the configured `DATABASE_URL` (default `data/droneguard.db`). Tables are created when the app starts.

### 3. Run the Dashboard
In a second PowerShell window, from the project root:
```powershell
.\.venv\Scripts\Activate.ps1
python -m streamlit run dashboard/app.py
```
Opens at **http://localhost:8501**. Set `DRONEGUARD_API_URL` in `.env` if the backend is hosted elsewhere.

### 4. Run Tests
```powershell
python -m pytest
```

---

## 🔧 Environment Variables

| Variable | Purpose |
|----------|---------|
| `DATABASE_URL` | Backend database; defaults to `sqlite:///./data/droneguard.db`. Production SQLite paths must be absolute and persistent |
| `DRONEGUARD_ENV` | `development` (default) or `production` |
| `DRONEGUARD_API_KEY` | Shared API key for backend and dashboard. Optional in development; **required in production**, at least 32 characters |
| `DRONEGUARD_API_URL` | FastAPI URL used by the dashboard; defaults to `http://127.0.0.1:8000`. Production requires a non-local HTTPS URL |
| `LOG_LEVEL` | Backend logging level; defaults to `INFO` |
| `GEMINI_API_KEY` | Optional server-side Gemini credential. Leave blank to disable Gemini |
| `GEMINI_MODEL` | Optional Gemini model identifier; defaults to `gemini-4-hydrogen` |

Set these in the local, git-ignored `.env` for development, or in your hosting platform's environment/secret settings for production. The committed `.env.example` is a template and contains no credentials.

---

## ✨ Optional Gemini Analyst

Gemini features are optional. To enable them, put a Google AI Studio key in the root, git-ignored `.env` (not `.env.example`):

```env
GEMINI_API_KEY=your-local-key
GEMINI_MODEL=gemini-4-hydrogen
```

- Uses the official `google-genai` Python SDK and its Interactions API (`client.interactions.create`) with **stateless** requests
- The dashboard shows **Configured** when a key is present, and **Connected** only after a successful provider response
- Click **Test Gemini connection** on the AI Analyst page to send one minimal request with the configured model
- Provider errors are reported without silently switching models
- If the key is absent, the rest of the dashboard keeps working

> 🔒 Never put the key in dashboard code, browser state, screenshots or commits.

---

## 🔌 API Examples

### Start a simulation session
If `start_time` is omitted, the API uses the current UTC time. `interval_seconds` is configurable so demos and tests can exercise loitering without waiting.

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/simulation/start `
  -ContentType "application/json" `
  -Body '{"scenario":"blue_truck_entering","interval_seconds":5}'
```

The response includes the session ID, processed frame count, observations, contextual events and alerts. A repeated vehicle can produce a low-severity alert.

```json
{
  "session_id": "generated-session-id",
  "scenario": "blue_truck_entering",
  "frame_count": 3,
  "observation_count": 3,
  "contextual_event_count": 3,
  "alert_count": 1,
  "alerts": [
    {
      "alert_type": "repeated_vehicle_sighting",
      "severity": "low",
      "object_type": "truck",
      "source_frame_ids": [
        "blue_truck_entering-session-id-000",
        "blue_truck_entering-session-id-001"
      ]
    }
  ]
}
```

### Process one validated frame

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/frames/process `
  -ContentType "application/json" `
  -Body '{"drone_id":"drone-demo","frame_id":"frame-demo-001","timestamp":"2025-01-01T12:00:00Z","latitude":37.4,"longitude":-122.0,"altitude_m":25,"frame_description":"A person enters the restricted zone.","drone_status":"active"}'
```

Returns an observation, the current contextual event and any new alerts.
Reusing a frame ID with **identical** data is idempotent (no memory update, no duplicate alert); with **different** data it returns **HTTP 409**.

### Endpoint reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/simulation/start` | Start a new simulation session |
| `POST` | `/api/frames/process` | Process one validated simulated frame |
| `GET` | `/api/events` | Persisted events (`event_type`, `object_type` filters) |
| `GET` | `/api/alerts` | Persisted alerts (`severity`, `alert_type`, `status` filters) |
| `GET` | `/api/search` | Search historical frames + observations |
| `GET` | `/api/session` | Active process-local session summary |
| `GET` | `/api/sessions` | Active and persisted session summaries |
| `GET` | `/health` | Checks API and database connection |
| `GET` | `/` | Application info |

```
GET /api/events?event_type=restricted_zone_entry&object_type=person
GET /api/alerts?severity=high&alert_type=restricted_zone_entry&status=new
GET /api/search?object_type=truck&object_description=blue&location=main%20gate
GET /api/search?start_time=2025-01-01T12:00:00Z&end_time=2025-01-01T13:00:00Z
```

- Event responses include linked observations and source frame IDs
- Alert responses include type, severity, status, security-event ID and source frame IDs
- Search responses include a result count and matching frame/observation details, with telemetry when available
- Invalid scenario names and invalid query ranges return **HTTP 422**

Status endpoints:

```json
{"application_name":"DroneGuard","version":"0.5.0","message":"DroneGuard simulation analyst is ready."}
{"status":"ok","database":"ok","session_id":"generated-session-id"}
```

---

## 🔐 API Authentication

- Every `/api/*` route requires the `X-API-Key` header when `DRONEGUARD_API_KEY` is configured
- The Streamlit **server** reads the same variable and adds the header to backend requests — the key never reaches browser code
- `/health`, `/`, `/docs` and `/openapi.json` stay public; the OpenAPI schema advertises the API-key header
- **Development:** `DRONEGUARD_ENV=development` is the default and an empty key keeps the local API open. Set a key in both processes to test authenticated requests
- **Production:** startup fails unless a strong `DRONEGUARD_API_KEY` (≥ 32 characters) is set

---

## 🚀 Deployment Preparation

> Not yet deployed. The localhost URL and relative SQLite path are development defaults.

Run the backend and dashboard as **separate services** and set variables in the hosting platform — never commit secrets. Configure the production variables first; development mode intentionally permits unauthenticated local API access.

```bash
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 1
python -m streamlit run dashboard/app.py --server.address 0.0.0.0 --server.port 8501
```

Production configuration (set in the platform's secret settings, not `.env.example`):

```env
DRONEGUARD_ENV=production
DRONEGUARD_API_KEY=<shared high-entropy secret, at least 32 characters>
DRONEGUARD_API_URL=https://<backend-host>
DATABASE_URL=sqlite:////<persistent-volume>/droneguard.db
```

- Production rejects a local or non-HTTPS dashboard backend URL, credentials embedded in that URL, and a relative SQLite path
- Use a persistent writable SQLite location, back it up, and verify the platform does not discard the mounted volume on restart
- The deployment environment must provide **TLS** for the API URL
- No CORS policy is configured — the dashboard calls FastAPI server-to-server
- **Run one backend worker:** agent memory and alert deduplication are process-local
- Store Gemini credentials only in the platform's secret manager and rotate any that were shared or committed

These instructions prepare the app for deployment but are not a deployment or a full security review.

---

## ⚠ Known Limitations

- 📝 Frame analysis uses simulated **text descriptions and rules**, not live video or computer vision
- 🧭 Correlation/tracking is heuristic and process-local; it does not prove real-world identity and resets on backend restart
- 🔑 The shared API key is minimal access control — not user-level authentication — and there is no built-in rate limiting. Public exposure needs a protected boundary
- 🧱 SQLite and the in-memory session manager suit a single-process prototype, not horizontal scaling
- ✨ Gemini depends on provider access and quota; deterministic alerts work without it

---

## 🔮 Roadmap

### ✅ Completed
- [x] Six deterministic simulation scenarios
- [x] Rule-based text analyzer
- [x] Contextual agent with sighting history
- [x] Loitering, restricted-zone and repeated-vehicle alert rules
- [x] SQLite persistence for frames, telemetry, observations, events and alerts
- [x] FastAPI interface with validation, search and filters
- [x] Optional shared API-key authentication
- [x] Streamlit dashboard with timeline, property layout and object-tracking explorer
- [x] Optional Gemini analyst (summaries + Q&A)
- [x] Unit, persistence and API integration tests

### 🔲 Upcoming
- [ ] User-level authentication
- [ ] Rate limiting
- [ ] Persisted agent memory across restarts
- [ ] Multi-worker / scalable database backend
- [ ] Live deployment

---

<div align="center">

**⭐ Star this repo if you found it useful! 🚀**

</div>
