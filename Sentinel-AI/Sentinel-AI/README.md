# Sentinel AI

Sentinel AI is an Intelligent Smart City Surveillance & Emergency Response Platform. The long-term goal is to combine live camera monitoring, AI-assisted incident detection, evidence handling, and coordinated emergency response in one system.

The project combines AI-assisted detection with a Human-in-the-Loop incident workflow. Detectors create incidents with `status = DETECTED`; they do not escalate emergencies directly.

## Current project status

- FastAPI backend exposes health and incident lifecycle APIs.
- SQLite + SQLAlchemy create the incident and camera-configuration tables on startup.
- React dashboard shows backend/database status, live camera preview and settings, incident alerts/history, and verification/escalation actions.
- Fire/smoke, intrusion, and vehicle accident detector scripts use the saved camera URL.
- Authentication and public access are not implemented; keep the demo services local.

## Project structure

```text
Sentinel-AI/
├── backend/
│   ├── data/                # SQLite file created at runtime (sentinel.db)
│   └── app/
│       ├── main.py
│       ├── config.py
│       ├── database.py
│       ├── api/incidents.py
│       ├── models/
│       ├── schemas/
│       └── services/incidents.py
├── frontend/
├── ai/
├── storage/
├── tests/
├── pytest.ini
├── .env.example
├── README.md
└── requirements.txt
```

## SQLite database setup

The default database is SQLite for local development. The path comes from `DATABASE_URL` in the environment (see `.env.example`). If that variable is unset, the backend uses:

`backend/data/sentinel.db`

The `backend/data/` directory and the database file are created automatically when the FastAPI process starts. Tables are created with SQLAlchemy `create_all`, and the default camera URL is inserted if no camera configuration exists. No sample incident rows are inserted.

Copy `.env.example` to `.env` only if you need local overrides. You can leave `DATABASE_URL` unset to use the default backend path.

## Incident model

Each incident stores:

`id`, `incident_id`, `incident_type`, `status`, `severity`, `confidence`, `camera_id`, `location`, `detected_at`, `verified_at`, `escalated_at`, `verified_by`, `evidence_image`, `evidence_video`, `created_at`, `updated_at`

Nullable until a later step fills them: `severity`, `verified_at`, `escalated_at`, `verified_by`, evidence paths.

Supported `incident_type` values: `FIRE`, `SMOKE`, `INTRUSION`, `ABANDONED_OBJECT`, `FALL`, `VIOLENCE`, `CROWD_ANOMALY`. Additional types can be added to the enum later.

Human-readable IDs are generated on the backend, for example `INC-20260914-000001`.

## Incident lifecycle

```text
AI Detection
    ↓
DETECTED
    ↓
Human Verification
    ├── FALSE → FALSE_POSITIVE
    │
    └── TRUE → VERIFIED
                    ↓
              Severity Assessment
                    ↓
                 ESCALATED
```

Rules enforced in backend service logic:

- New incidents always start as `DETECTED`.
- `DETECTED` may become `FALSE_POSITIVE` or `VERIFIED`.
- `VERIFIED` may become `ESCALATED` with severity `LOW`, `MEDIUM`, or `HIGH`.
- `FALSE_POSITIVE` cannot become `VERIFIED` or `ESCALATED`.
- `ESCALATED` cannot move backward.
- Incidents cannot be created as `VERIFIED` or `ESCALATED`.
- Verification records `verified_at` and `verified_by`.
- Escalation records `escalated_at` and requires a severity value.

## API endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Backend status plus a live SQLite connectivity check |
| POST | `/api/incidents` | Create an incident (`DETECTED`) |
| GET | `/api/incidents` | List incidents (empty list if none) |
| GET | `/api/incidents/{incident_id}` | Get one incident (`404` if missing) |
| POST | `/api/incidents/{incident_id}/verify` | Observer TRUE/FALSE decision |
| POST | `/api/incidents/{incident_id}/escalate` | Escalate a VERIFIED incident |
| GET | `/api/camera` | Read the configured camera stream URL (loopback clients only) |
| PUT | `/api/camera` | Save a validated camera stream URL (loopback clients only) |
| POST | `/api/camera/test` | Test a camera stream endpoint (loopback clients only) |

### Example requests

Create:

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/incidents -ContentType "application/json" -Body '{"incident_type":"FIRE"}'
```

Verify:

```json
{"decision":"TRUE","verified_by":"Observer"}
```

or

```json
{"decision":"FALSE","verified_by":"Observer"}
```

Escalate:

```json
{"severity":"HIGH"}
```

Health:

```json
{
  "status": "online",
  "service": "Sentinel AI",
  "database": "connected"
}
```

If SQLite is unreachable, `database` is `disconnected` and `status` is `degraded`.

## Camera settings and detector streams

Use **Camera Settings** on the dashboard to set the full HTTP/HTTPS stream URL, test it,
save it, or refresh its preview. An IP Webcam address must use the video endpoint, for
example `http://192.168.0.105:8080/videofeed`, not the app homepage. A successful save
persists to the `camera_configuration` table in the existing SQLite database. The optional
`CAMERA_STREAM_URL` environment setting supplies the initial value when that row is first
created; later dashboard changes remain in SQLite.

The camera configuration API returns the stream URL only to loopback clients. The backend
and Vite development server default to `127.0.0.1`; keep them local and do not use public
port forwarding. The browser loads the saved preview directly from the camera, so the
dashboard browser must be able to reach the camera on the local network.

Fire/smoke, intrusion, and accident detectors request the saved URL from the local backend
at startup. Changing the dashboard setting affects subsequent detector starts; restart a
detector that is already running to switch its stream. `ai/run_accident.py` still accepts
an optional `--stream-url` for a one-run override.

To run a vehicle-model check against prerecorded footage without sending incidents to the
backend, run:

```powershell
.\.venv\Scripts\python.exe ai\test_accident_video.py
```

The default clip is `storage\clips\traffic-sao-paulo.mp4`. Supply `--video <path>` to use
another video and `--interval 3` to set the seconds between sampled frames. The sample
“Traffic in Sao Paulo, Brazil” is by Thomaz Kravezuk, from
[Internet Archive](https://archive.org/details/2014103130), under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); see
`storage\clips\ATTRIBUTION.txt`. This is inference-only testing: it does not create
incidents or evidence.

## Create a Python virtual environment

From the project root (`Sentinel-AI/`):

**Windows (PowerShell)**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

## Install backend dependencies

```bash
pip install -r requirements.txt
```

## Install frontend dependencies

```bash
cd frontend
npm install
```

## Run the FastAPI backend

```bash
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Backend URL: `http://127.0.0.1:8000`

## Run the React frontend

```bash
cd frontend
npm run dev
```

Frontend URL: `http://127.0.0.1:5173`

## One-click Windows demo launcher

On Windows, double-click `start_sentinel.bat` in the project root. The launcher checks
for the project files, `.venv\Scripts\python.exe`, Node.js/npm, and installed frontend
dependencies before starting anything. It starts the backend and waits for
`http://127.0.0.1:8000/api/health` to report an online backend with a connected database,
then starts Vite and waits for the Sentinel dashboard at `http://127.0.0.1:5173` before
opening the default browser.

When prompted, choose **Fire/Smoke**, **Intrusion**, **Car Accident (prerecorded demo)**,
or **Dashboard Only**. The car-accident launcher option runs the vehicle detector against
`storage\clips\traffic-sao-paulo.mp4`, so it does not depend on a live phone feed. A
selected detector starts in its own visible console. The launcher prevents a
second detector started by the same launcher session. Existing healthy backend or
frontend services on the expected ports are reused and are not stopped by this launcher.

Double-click `stop_sentinel.bat` to stop only the backend, frontend, or detector console
processes recorded as started by this launcher. It verifies each saved PID against its
executable, command line, and start time before stopping it; unrelated services are left
alone. Closing the launcher window does not stop the services.

Backend/frontend output is retained under `storage\launcher\logs\`; detector output is
shown in its console and saved there as well. Runtime PID tracking is kept in
`storage\launcher\runtime.json`. If Node.js/npm or frontend dependencies are missing, the
launcher explains the setup needed; it does not install packages automatically. Install
frontend packages manually with `cd frontend` followed by `npm install`. If the virtual
environment is missing or incomplete, follow the Python environment and dependency
installation steps above.

## Run an AI detector

With the backend running, launch one of these from the project root in a separate terminal:

```powershell
.\.venv\Scripts\python.exe ai\run_fire_smoke.py
.\.venv\Scripts\python.exe ai\run_intrusion.py
.\.venv\Scripts\python.exe ai\run_accident.py
.\.venv\Scripts\python.exe ai\run_accident.py --video storage\clips\traffic-sao-paulo.mp4
```

## Run tests

From the project root, with the virtual environment activated:

```bash
pytest -v
```

Tests use an isolated temporary SQLite file. They do not write to `backend/data/sentinel.db`.

## Test the dashboard

1. Start the backend, then start the frontend.
2. Open `http://127.0.0.1:5173`.
3. Confirm **Backend connection** is **Backend Online**.
4. Confirm **Database** is **Connected** from the health response.
5. Confirm **Active incidents** is `0` when the database has no rows.
