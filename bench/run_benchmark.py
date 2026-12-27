"""
Benchmark runner for the Jev triage test.

For each incident it:
  1. resets everything to healthy,
  2. waits until Prometheus shows no firing or pending alerts,
  3. tells the backend which incident is starting,
  4. writes the answer key (true cause + correct action) BEFORE the fault,
  5. triggers one fault,
  6. waits until the backend has saved both models' answers.

Run from the project root (the folder with docker-compose.yml), with FastAPI running:

    python bench/run_benchmark.py --batch A --count 40
    python bench/run_benchmark.py --batch B --count 40
"""

import argparse
import csv
import json
import random
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
GROUND_TRUTH = ROOT / "bench" / "ground_truth.csv"
DECISIONS = ROOT / "backend" / "results" / "decisions.jsonl"

EMITTER = "http://localhost:3000"
UPSTREAM = "http://localhost:4000"
PROMETHEUS = "http://localhost:9090"
BACKEND = "http://localhost:8000"

# fault name -> (true root cause, correct action)
FAULTS = {
    "out_of_memory":     ("out_of_memory", "restart"),
    "db_pool_exhausted": ("db_pool_exhausted", "restart"),
    "disk_full":         ("disk_full", "page"),
    "upstream_timeout":  ("upstream_timeout", "page"),
    "database_down":     ("database_down", "page"),
}

FIELDS = ["incident_id", "batch", "fault", "true_cause", "correct_action", "started_at"]


# ---------- helpers ----------

def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def docker(*args: str) -> None:
    subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def get(url: str, timeout: float = 5.0):
    return httpx.get(url, timeout=timeout)


# ---------- steps ----------

def reset_everything() -> None:
    """Undo every possible fault and start a fresh emitter container."""
    try:
        get(f"{UPSTREAM}/fault/reset")
    except Exception:
        pass
    docker("start", "postgres")
    docker("up", "-d", "--force-recreate", "emitter")

    # wait until /work answers "ok"
    for _ in range(60):
        try:
            if get(f"{EMITTER}/work").text == "ok":
                return
        except Exception:
            pass
        time.sleep(2)
    raise RuntimeError("Emitter did not become healthy after reset")


def active_alerts() -> list[str]:
    alerts = get(f"{PROMETHEUS}/api/v1/alerts").json()["data"]["alerts"]
    return [f"{a['labels'].get('alertname')} ({a['state']})"
            for a in alerts if a["state"] in ("firing", "pending")]


def wait_until_no_alerts(timeout_s: int = 300) -> bool:
    """Wait until Prometheus has no firing or pending alerts. Returns False on timeout."""
    start = time.time()
    while time.time() - start < timeout_s:
        if not active_alerts():
            return True
        time.sleep(5)
    log(f"Still active after {timeout_s}s: {', '.join(active_alerts())}")
    return False


def reset_until_clear(attempts: int = 3) -> None:
    """Reset and wait for a clean state; retry the reset if alerts get stuck."""
    for attempt in range(1, attempts + 1):
        reset_everything()
        if wait_until_no_alerts():
            return
        log(f"Alerts stuck, resetting again (attempt {attempt + 1} of {attempts})...")
    raise RuntimeError("Alerts did not clear after several resets. Check http://localhost:9090/alerts")


def trigger(fault: str) -> None:
    if fault == "out_of_memory":
        get(f"{EMITTER}/fault/oom")
    elif fault == "db_pool_exhausted":
        get(f"{EMITTER}/fault/db-pool")
    elif fault == "disk_full":
        get(f"{EMITTER}/fault/disk", timeout=30)
    elif fault == "upstream_timeout":
        get(f"{UPSTREAM}/fault/slow")
    elif fault == "database_down":
        docker("stop", "postgres")


def wait_for_result(incident_id: str, triggered_at: datetime, timeout_s: int = 300) -> dict | None:
    """Wait until the backend has saved a NEW result for this incident (saved after the trigger)."""
    start = time.time()
    while time.time() - start < timeout_s:
        if DECISIONS.exists():
            for line in DECISIONS.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                if record.get("incident_id") != incident_id:
                    continue
                saved_at = datetime.fromisoformat(record["received_at"])
                if saved_at > triggered_at:
                    return record
        time.sleep(5)
    return None


# ---------- answer key ----------

def existing_count(batch: str) -> int:
    if not GROUND_TRUTH.exists():
        return 0
    with GROUND_TRUTH.open(encoding="utf-8") as f:
        return sum(1 for row in csv.DictReader(f) if row["batch"] == batch)


def write_truth(row: dict) -> None:
    new_file = not GROUND_TRUTH.exists()
    GROUND_TRUTH.parent.mkdir(exist_ok=True)
    with GROUND_TRUTH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow(row)


def fault_plan(count: int, seed: str) -> list[str]:
    """Equal number of each fault, in random order."""
    names = list(FAULTS)
    plan = [names[i % len(names)] for i in range(count)]
    random.Random(seed).shuffle(plan)
    return plan


# ---------- main ----------

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch", required=True, choices=["A", "B"])
    parser.add_argument("--count", type=int, default=40)
    args = parser.parse_args()

    done = existing_count(args.batch)
    plan = fault_plan(args.count, seed=f"batch-{args.batch}")[done:]
    if not plan:
        log(f"Batch {args.batch} already has {done} incidents. Nothing to do.")
        return
    log(f"Batch {args.batch}: {done} done, {len(plan)} to go.")

    for i, fault in enumerate(plan, start=done + 1):
        incident_id = f"{args.batch}-{i:03d}"
        true_cause, action = FAULTS[fault]

        log(f"{incident_id}: resetting...")
        reset_until_clear()

        httpx.post(f"{BACKEND}/api/v1/bench/incident", json={"incident_id": incident_id}, timeout=5)

        triggered_at = datetime.now(timezone.utc)
        write_truth({
            "incident_id": incident_id,
            "batch": args.batch,
            "fault": fault,
            "true_cause": true_cause,
            "correct_action": action,
            "started_at": triggered_at.isoformat(),
        })

        log(f"{incident_id}: triggering {fault}")
        trigger(fault)

        record = wait_for_result(incident_id, triggered_at)
        if record is None:
            log(f"{incident_id}: NO RESULT within 5 minutes (check FastAPI terminal)")
            continue

        jev = record["jev"].get("root_cause", record["jev"].get("error"))
        llm = record["llm"].get("root_cause", record["llm"].get("error"))
        log(f"{incident_id}: truth={true_cause} | Jev={jev} | LLM={llm}")

    log("Batch finished. Resetting...")
    reset_everything()
    log("If any LLM answers failed (e.g. 429), fill them with: python bench/fill_llm.py")


if __name__ == "__main__":
    main()
