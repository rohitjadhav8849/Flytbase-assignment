# DroneGuard

DroneGuard is a security-analysis prototype for a monitored property. It connects
deterministic simulated frame descriptions to rule-based analysis, in-memory
context tracking, alert rules, SQLite persistence, and a FastAPI interface.

The simulator processes **text descriptions**, not image frames. This prototype
does not perform computer-vision detection or real-world person/vehicle
identification.

## Architecture and tech stack

The Streamlit dashboard calls the FastAPI backend through an HTTP client. The
backend runs the simulator, rule-based analyzer, contextual agent, and
deterministic alert engine, then persists records in SQLite. The dashboard does
not import backend internals or access the database. Gemini is an optional
analyst and does not create, suppress, or change deterministic alerts.

- Python, FastAPI, Pydantic, SQLAlchemy, and SQLite
- Streamlit for the dashboard
- Google Gen AI SDK for optional Gemini analysis
- Pytest and HTTPX for testing

## Current modules

- `backend/config.py` loads database, logging, and optional Gemini settings from
  environment variables and `.env`.
- `backend/database.py` creates the SQLAlchemy engine/session factory and exposes
  explicit table initialization.
- `backend/models.py` defines drone, frame, telemetry, observation, security
  event, and alert persistence models.
- `backend/simulator.py` emits validated frame-description and telemetry
  records for six scenarios. API runs use fresh UTC timestamps and session-scoped
  frame IDs; direct simulator calls remain repeatable for tests.
- `backend/analyzer.py` extracts rule-based observations from descriptions.
- `backend/agent.py` groups observations into in-memory contextual events.
- `backend/alert_engine.py` evaluates loitering, restricted-zone, and repeated
  vehicle rules.
- `backend/main.py` connects the modules through FastAPI.
- `backend/schemas.py` defines validated API requests and responses.
- `backend/session_manager.py` keeps agent and alert state for the current
  simulation session.
- `dashboard/api_client.py` communicates with FastAPI over HTTP; the dashboard
  does not import backend modules or open SQLite.
- `dashboard/components/` contains reusable metric, alert, search and AI views,
  plus the visual processing pipeline, UTC timeline, property layout, and
  object-tracking explorer.
- `dashboard/gemini_analyst.py` optionally summarizes retrieved API records
  using Google's Gen AI SDK. Gemini does not change alert rules.
- `tests/` covers unit behavior, SQLite persistence, and API integration.

SQLite frame, telemetry, observation, event, and alert records persist across
restarts. The active agent memory and alert deduplication state do not: a restart
starts a new in-memory session. Loitering duration is the span between sample
timestamps, not proof of uninterrupted presence.

## Setup (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

If using the workspace's existing virtual environment, activate it with
`.\venv\Scripts\Activate.ps1` instead.

## Environment variables

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Backend database; defaults to `sqlite:///./data/droneguard.db`. Production SQLite paths must be absolute and persistent. |
| `DRONEGUARD_ENV` | `development` (default) or `production`. |
| `DRONEGUARD_API_KEY` | Shared API key for the backend and dashboard. Optional in development; required in production and at least 32 characters. |
| `DRONEGUARD_API_URL` | FastAPI URL used by the dashboard; defaults to `http://127.0.0.1:8000` for local development. Production requires a non-local HTTPS URL. |
| `LOG_LEVEL` | Backend logging level; defaults to `INFO`. |
| `GEMINI_API_KEY` | Optional server-side Gemini credential. Leave blank to disable Gemini. |
| `GEMINI_MODEL` | Optional Gemini model identifier; defaults to `gemini-4-hydrogen`. |

Set these in the local, git-ignored `.env` file for development or in the
deployment platform's environment/secret settings for production. The committed
`.env.example` is a template and contains no credentials.

## Run tests

```powershell
python -m pytest
```

The SQLite database defaults to `data/droneguard.db`. Tables are created
when the FastAPI application starts.

## Run the API

From the project root, activate the environment and run:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn backend.main:app --reload
```

For the workspace's pre-existing environment, use
`.\venv\Scripts\Activate.ps1` instead.

FastAPI's interactive Swagger UI is available at <http://127.0.0.1:8000/docs>.
The server uses the configured `DATABASE_URL`; by default it writes to
`data/droneguard.db`.

## Run the Streamlit dashboard

Start the backend in one PowerShell window using the command above. In a second
window, from the project root:

```powershell
.\.venv\Scripts\Activate.ps1
python -m streamlit run dashboard/app.py
```

The dashboard opens at <http://localhost:8501>. Set `DRONEGUARD_API_URL` in the
local `.env` if the backend is hosted elsewhere.

Gemini features are optional. To enable them, put a Google AI Studio API key in
the root, git-ignored `.env` file (not `.env.example`, which is only a template):

```text
GEMINI_API_KEY=your-local-key
GEMINI_MODEL=gemini-4-hydrogen
```

Never put the key into dashboard code, browser state, screenshots, or commits.
The Gemini integration uses the official `google-genai` Python SDK and its
Interactions API (`client.interactions.create`) with stateless requests. The
default is `gemini-4-hydrogen`; configure a different verified model explicitly
in the local `.env` if needed. The dashboard shows “Configured” when a key is
present and shows “Connected” only after a successful provider response. Click
**Test Gemini connection** on the AI Analyst page to send one minimal stateless
request using the configured model. Provider errors are reported without
silently switching models. If the key is absent, the rest of the dashboard
remains available.

## Deployment preparation (not yet deployed)

The localhost URL and relative SQLite path are development defaults. Run the
backend and dashboard as separate services, and set their environment
variables in the hosting platform rather than committing secrets:

Before using these public-bind commands, configure the production environment
variables described below. Development mode intentionally permits unauthenticated
local API access.

```sh
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 1
python -m streamlit run dashboard/app.py --server.address 0.0.0.0 --server.port 8501
```

Run each command in its own service/process. Set `DATABASE_URL` to a
**persistent** writable SQLite location, for example
`sqlite:////mounted-data/droneguard.db`, and set `DRONEGUARD_API_URL` to the
backend address reachable from the dashboard service. The dashboard calls the
backend server-to-server; it does not connect to SQLite. Back up the persistent
database and verify that the hosting platform does not discard its mounted
volume during restarts.

### API authentication

Every `/api/*` route requires the `X-API-Key` header when
`DRONEGUARD_API_KEY` is configured. The Streamlit server reads the same
environment variable and adds the header to its backend requests; the key is
not sent to browser code. `/health`, `/`, `/docs`, and `/openapi.json` remain
public. The generated OpenAPI schema advertises the API-key header.

For local development, `DRONEGUARD_ENV=development` is the default and an
empty API key preserves the existing open local API. Set a key in both
processes to test authenticated local requests. Production fails at startup
unless a strong `DRONEGUARD_API_KEY` (at least 32 characters) is configured.
Set the following values in the hosting platform's secret/configuration
settings; do not copy production values into `.env.example`:

```text
DRONEGUARD_ENV=production
DRONEGUARD_API_KEY=<shared high-entropy secret, at least 32 characters>
DRONEGUARD_API_URL=https://<backend-host>
DATABASE_URL=sqlite:////<persistent-volume>/droneguard.db
```

Production rejects a local or non-HTTPS dashboard backend URL, credentials
embedded in that URL, and a relative SQLite path. `/health` remains
unauthenticated for platform probes.
The deployment environment must provide TLS for the API URL; no CORS policy is
configured because the dashboard talks to FastAPI server-to-server, not from
browser JavaScript.

The agent memory and alert deduplication state are process-local. Run one
backend worker; restarting it begins a new in-memory session, while persisted
SQLite records remain. SQLite and the in-memory session manager are intended
for this single-process prototype, not horizontally scaled deployment. This
shared API key is minimal access control, not user-level authentication or
rate limiting; add a rate-limiting boundary before unrestricted public use.

Store Gemini credentials only in the platform's secret manager, and rotate any
credential that has been shared or committed. These instructions prepare the
app for deployment but do not constitute deployment or a full security review.

## Known limitations

- Frame analysis uses simulated text descriptions and rules, not live video or
  computer vision.
- Correlation/tracking context is heuristic and process-local; it does not prove
  real-world identity and resets when the backend restarts.
- The shared API key is not user-level authentication and there is no built-in
  rate limiting. Public exposure requires an appropriate protected boundary.
- Gemini is optional and its availability depends on provider access and quota;
  deterministic alerts continue to work without it.

## API examples

Start a new simulation session. If omitted, the API assigns the current UTC time
as its start time. `interval_seconds` is configurable so tests or demos can
exercise the loitering rule without waiting:

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/simulation/start `
  -ContentType "application/json" `
  -Body '{"scenario":"blue_truck_entering","interval_seconds":5}'
```

The response includes the session ID, processed frame count, observations,
contextual events, and alerts. A repeated vehicle can produce a low-severity
alert.

Example summary response (fields shortened for readability):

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

Process one validated simulated frame:

```powershell
Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8000/api/frames/process `
  -ContentType "application/json" `
  -Body '{"drone_id":"drone-demo","frame_id":"frame-demo-001","timestamp":"2025-01-01T12:00:00Z","latitude":37.4,"longitude":-122.0,"altitude_m":25,"frame_description":"A person enters the restricted zone.","drone_status":"active"}'
```

This returns an observation, the current contextual event, and any newly
generated alerts. Reusing the same frame ID with identical data is idempotent
and does not update agent memory or create another alert; reusing it with
different data returns HTTP 409. API-generated frame IDs include the simulation
session ID so separate runs remain distinct.

The root and health endpoints return small JSON status objects:

```json
{"application_name":"DroneGuard","version":"0.5.0","message":"DroneGuard simulation analyst is ready."}
{"status":"ok","database":"ok","session_id":"generated-session-id"}
```

Read persisted events and alerts, with optional filters:

```text
GET /api/events?event_type=restricted_zone_entry&object_type=person
GET /api/alerts?severity=high&alert_type=restricted_zone_entry&status=new
```

`GET /api/session` returns the active process-local session summary.
`GET /api/sessions` lists the active and persisted session summaries.

An event response includes its linked observations and source frame IDs. An
alert response includes its alert type, severity, status, security-event ID, and
source frame IDs.

Search historical frames and their observations:

```text
GET /api/search?object_type=truck&object_description=blue&location=main%20gate
GET /api/search?start_time=2025-01-01T12:00:00Z&end_time=2025-01-01T13:00:00Z
```

Search responses contain a result count and matching frame/observation details,
including telemetry when available.

`GET /` reports application information, and `GET /health` checks both the API
and its database connection. Invalid scenario names and invalid query ranges
return HTTP 422.
