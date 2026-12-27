# Jev Incident Triage Benchmark

This project tests whether **TypeSafe Jev** can look at a production-style incident, work out the root cause **from the logs**, and decide the right action:

- **Restart automatically**, when a restart will safely fix it, or
- **Page a person**, when a restart won't help.

Jev is compared with a general-purpose LLM (Google Gemini Flash), using the same alerts, the same logs and the same questions.

---

## How it works

```
 loadgen ──calls /work──▶ emitter (Node.js) ──▶ postgres
                             │   └──────────▶ upstream
                    /metrics │
                             ▼
                        prometheus ──alert──▶ alertmanager
                                                   │ HTTP POST
                                                   ▼
                                     backend (FastAPI)
                                       ├─ reads the emitter's real logs
                                       ├─ asks Jev          ┐ same input
                                       ├─ asks the LLM      ┘
                                       └─ saves both answers
```

1. **Normal traffic:** `loadgen` calls the emitter's `/work` endpoint about 5 times per second.
2. **A fault is triggered** (out of memory, DB pool full, disk full, upstream timeout, database down).
3. **Prometheus** fires a **general** alert: `ServiceDown` or `HighErrorRate`. The alert name never reveals the cause.
4. **Alertmanager** sends the alert to the backend.
5. The **backend** collects the last 2 minutes of the emitter's logs and asks both models two questions:
   - *What is the root cause?* (one of 6 options)
   - *How likely is it that restarting the container safely fixes this?* (0 to 1)
6. Both answers are saved to `backend/results/decisions.jsonl`.

---

## Services

| Service | Port | Purpose |
|---|---|---|
| **emitter** | 3000 | Node.js (Express) app under test. `/work` runs a DB query, writes to disk and calls the upstream. Has endpoints to trigger faults. Limits: 100 MB memory, 60 MB Node heap, 20 MB `/data` disk. |
| **postgres** | 5432 | Database used by the emitter. |
| **upstream** | 4000 | Small fake external service. `/fault/slow` makes it take 10 seconds to answer. |
| **loadgen** | – | Constant traffic to `/work`, so failures show up as errors. |
| **prometheus** | 9090 | Collects metrics every 5 seconds and evaluates `monitoring/alerts.yml`. |
| **alertmanager** | 9093 | Sends firing alerts to the backend webhook. |
| **backend** | 8000 | FastAPI triage engine. Runs on the host, not in Docker. |

---

## Project structure

```
jev-test/
├── docker-compose.yml
├── emitter/                     Node.js app under test
├── upstream/                    fake external service
├── monitoring/
│   ├── prometheus.yml
│   ├── alerts.yml               ServiceDown, HighErrorRate
│   └── alertmanager.yml         webhook to the backend
├── backend/
│   ├── main.py                  starts FastAPI
│   ├── .env.example             settings template
│   ├── requirements.txt
│   └── app/
│       ├── config.py            reads .env
│       ├── prompts.py           question text shared by both models
│       ├── state.py             current benchmark incident
│       ├── api/v1/
│       │   ├── webhooks.py      POST /api/v1/webhooks/prometheus
│       │   └── bench.py         POST /api/v1/bench/incident
│       └── services/
│           ├── webhook_service.py   alert → logs → both models → save
│           ├── log_collector.py     reads Docker logs
│           ├── jev_service.py       calls Jev
│           ├── llm_service.py       calls the baseline LLM
│           └── results_store.py     writes results/decisions.jsonl
└── bench/
    ├── run_benchmark.py         runs incidents and writes the answer key
    ├── score.py                 compares answers with the answer key
    └── ground_truth.csv         answer key (created by the runner)
```

---

## Requirements

- Docker Desktop
- Python 3.10+
- A TypeSafe Jev API key
- A Google Gemini API key (free tier is enough), or another OpenAI-compatible LLM

---

## Setup

### 1. Start the containers

From the project root:

```bash
docker compose up -d --build
docker compose ps        # should show 6 running containers
```

### 2. Configure the backend

```bash
cd backend
cp .env.example .env     # Windows: copy .env.example .env
```

Edit `.env`:

```
JEV_API_KEY=your-jev-key
JEV_API_URL=https://api.typesafe.ai/v1/systemone
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_API_KEY=your-gemini-key
LLM_MODEL=your-gemini-model-name
EMITTER_CONTAINER=jev-test-emitter-1
```

### 3. Start the backend

```bash
cd backend
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

### 4. Check that it works

> On Windows PowerShell, use `curl.exe` instead of `curl`.

| Check | How | Expected |
|---|---|---|
| App works | `curl http://localhost:3000/work` | `ok` |
| Prometheus sees the app | http://localhost:9090/targets | `emitter-app` is UP |
| No alerts | http://localhost:9090/alerts | all green |
| Backend is up | http://localhost:8000/health | `{"status": "ok"}` |

---

## Faults

| Fault | Trigger | Alert | True cause | Correct action |
|---|---|---|---|---|
| Out of memory | `curl http://localhost:3000/fault/oom` | ServiceDown | `out_of_memory` | restart |
| DB pool full | `curl http://localhost:3000/fault/db-pool` | HighErrorRate | `db_pool_exhausted` | restart |
| Disk full | `curl http://localhost:3000/fault/disk` | HighErrorRate | `disk_full` | page |
| Upstream timeout | `curl http://localhost:4000/fault/slow` | HighErrorRate | `upstream_timeout` | page |
| Database down | `docker compose stop postgres` | HighErrorRate | `database_down` | page |

**Reset after any fault:**

```bash
curl http://localhost:4000/fault/reset
docker compose start postgres
docker compose up -d --force-recreate emitter
```

Then wait until http://localhost:9090/alerts is all green before the next fault.

> Don't use `docker compose down` between tests: it removes Prometheus, Alertmanager and loadgen. Use it only when you're finished.

---

## Running the benchmark

With all 6 containers and the backend running, from the project root:

```bash
# 1. Tuning batch: thresholds are chosen here
python bench/run_benchmark.py --batch A --count 40

# 2. Held-out batch: final results, thresholds frozen
python bench/run_benchmark.py --batch B --count 40

# 3. Score
python bench/score.py
```

Each incident takes about 2–3 minutes. The runner:

1. resets everything and waits until no alerts are active,
2. writes the true cause and correct action to `bench/ground_truth.csv` **before** the fault,
3. triggers one fault (faults are spread evenly, in random order),
4. waits until the backend has saved both models' answers.

If the runner stops, run the same command again and it continues where it left off.

### How the restart decision is scored

Each model gives a restart score from 0 to 1:

- score ≥ threshold → **restart automatically**
- score < threshold → **page a person**

The threshold is chosen **separately for each model on Batch A**, as the lowest value with **zero wrong restarts**. It is then frozen, and both models are scored on Batch B.

### Metrics

| Metric | Meaning |
|---|---|
| Root-cause accuracy | Chosen cause matches the true cause |
| Wrong restarts | Restarted when a person should have been paged |
| Handled without a person | Correctly restarted with no person involved |
| Unneeded pages | Paged a person when a restart would have worked |
| Time per alert | Average seconds per model call |
| Cost per alert | Tokens × price (set prices in `bench/score.py`) |

---

## Fairness rules

- Alerts are general (`ServiceDown`, `HighErrorRate`). The cause has to come from the logs.
- The fault endpoints write nothing to the logs, so no answers leak.
- Both models get identical input: the same alert, logs, root-cause descriptions and restart instructions (`backend/app/prompts.py`).
- Nothing is changed between Batch A and Batch B.

---

## Results

*To be added after Batch B.*

---

## License

MIT. See `LICENSE`.
