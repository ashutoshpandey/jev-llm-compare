# Jev Incident Triage — Automated Triage & Remediation with TypeSafe Jev

This project tests whether **TypeSafe Jev** can look at a real production-style incident, work out the root cause from the logs, and decide the right action:

- **Restart automatically**, when a restart will fix it safely, or
- **Page a person**, when a restart won't help or is risky.

We break a small test service on purpose, let monitoring detect the problem, and send the alert plus real logs to a triage engine that asks Jev what to do. Jev's answers are then compared with a normal large language model (LLM) on the same incidents.

---

## How it works

```
 loadgen ──calls /work──▶ emitter (Node.js) ──▶ postgres
                             │   │
                             │   └──────────▶ upstream
                             │
                    /metrics │ (every 5s)
                             ▼
                        prometheus ──alert──▶ alertmanager
                                                   │
                                          webhook  │
                                                   ▼
                                     backend (FastAPI triage engine)
                                       │  reads container logs
                                       │  asks TypeSafe Jev API
                                       ▼
                             restart container  OR  page a person
```

1. **Run normally:** `loadgen` sends steady traffic to the `emitter` app.
2. **Break something:** we trigger a fault (out of memory, full DB pool, full disk, slow upstream, database down).
3. **Detect:** Prometheus sees errors or the service going down and fires a **general** alert (no cause in the alert name).
4. **Triage:** Alertmanager sends the alert to the backend. The backend collects the container's real logs and asks Jev for the root cause and action.
5. **Act:** if Jev's confidence and safety scores pass the thresholds, the backend restarts the container. Otherwise it pages a person.

---

## Services

| Service          | Port | What it does                                                                                                                                                                                                                                                      |
| ---------------- | ---- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **emitter**      | 3000 | The Node.js (Express) app under test. Serves normal traffic on `/work`, exposes metrics on `/metrics`, and has endpoints to trigger faults. Limited to 100 MB memory and a 20 MB `/data` disk so faults are quick to reproduce.                                   |
| **postgres**     | 5432 | PostgreSQL database used by the emitter. Every `/work` request runs a small query.                                                                                                                                                                                |
| **upstream**     | 4000 | A tiny fake external service the emitter calls on every request. Can be switched to "slow" mode to simulate an upstream timeout.                                                                                                                                  |
| **loadgen**      | –    | Sends about 5 requests per second to `/work`, all the time. Without traffic, a broken service produces no errors to alert on.                                                                                                                                     |
| **prometheus**   | 9090 | Scrapes the emitter's metrics every 5 seconds and evaluates the alert rules in `monitoring/alerts.yml`.                                                                                                                                                           |
| **alertmanager** | 9093 | Receives firing alerts from Prometheus and sends them as a webhook to the backend.                                                                                                                                                                                |
| **backend**      | 8000 | FastAPI triage engine, run on the host machine (not in Docker). Contains: **WebhookService** (receives alerts), **PolicyEngine** (builds the Jev request from logs and applies thresholds) and **RemediationService** (restarts containers using the Docker SDK). |

---

## Project structure

```
jev-test/
├── docker-compose.yml        # all containers
├── emitter/                  # Node.js app under test
│   ├── app.js
│   ├── package.json
│   └── Dockerfile
├── upstream/                 # fake external service
│   ├── server.js
│   └── Dockerfile
├── monitoring/
│   ├── prometheus.yml        # scrape config
│   ├── alerts.yml            # alert rules
│   └── alertmanager.yml      # webhook to backend
└── backend/                  # FastAPI triage engine (Jev)
```

---

## Requirements

- Docker Desktop (with Docker Compose)
- Python 3.10+ (for the backend)
- A TypeSafe Jev API key

---

## How to run

### 1. Start the containers

From the project folder:

```bash
docker compose up -d --build
```

Check that everything is running:

```bash
docker compose ps
```

### 2. Start the backend

In a second terminal:

```bash
cd backend
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

Set your Jev API key as an environment variable before starting (adjust the name to match the backend code).

### 3. Check that it works

> On Windows PowerShell, use `curl.exe` instead of `curl`.

| Check                 | How                                                         |
| --------------------- | ----------------------------------------------------------- |
| App responds          | `curl http://localhost:3000/work` → `ok`                    |
| Metrics are collected | Open http://localhost:9090 and search `http_requests_total` |
| Alerts are visible    | Open http://localhost:9090/alerts or http://localhost:9093  |
| Backend is up         | Open http://localhost:8000/docs                             |

---

## Triggering faults

| Fault                   | Command                                    | Correct action |
| ----------------------- | ------------------------------------------ | -------------- |
| Out of memory           | `curl http://localhost:3000/fault/oom`     | Restart        |
| DB connection pool full | `curl http://localhost:3000/fault/db-pool` | Restart        |
| Upstream timeout        | `curl http://localhost:4000/fault/slow`    | Page a person  |
| Database down           | `docker compose stop postgres`             | Page a person  |
| Disk full               | _(coming in Step 3)_                       | Page a person  |

Undo a fault:

```bash
curl http://localhost:4000/fault/reset     # upstream back to normal
docker compose start postgres              # database back up
docker compose restart emitter             # clears memory, DB pool and disk
```

Watch what happens:

```bash
docker compose logs -f emitter
```

---

## The benchmark (in progress)

The goal is to measure Jev's judgment against a normal LLM, using the same alerts, logs and questions.

1. Trigger 50–100 incidents across all fault types, recording the true cause and correct action **before** each run.
2. Use only general alerts (`ServiceDown`, `HighErrorRate`), so the cause has to come from the logs.
3. **Batch A:** choose the confidence and safety thresholds.
4. **Batch B (held out):** run once with frozen thresholds and report these results.

Metrics reported for each system:

- Root-cause accuracy
- Wrong restarts (should have paged a person)
- Incidents handled without a person
- Time and cost per alert

| Step                                                       | Status      |
| ---------------------------------------------------------- | ----------- |
| 1. Fix basics (require path, pool size)                    | Done        |
| 2. Normal endpoint, request counter, constant traffic      | Done        |
| 3. More fault types (disk full, DB down, upstream timeout) | In progress |
| 4. Generic alerts                                          | To do       |
| 5. Backend reads real container logs                       | To do       |
| 6. Test runner with ground truth                           | To do       |
| 7. Batch A / Batch B runs                                  | To do       |
| 8. Scoring and results                                     | To do       |

---
