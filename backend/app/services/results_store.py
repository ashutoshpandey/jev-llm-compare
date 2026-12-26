import json
from pathlib import Path

RESULTS_FILE = Path("results/decisions.jsonl")


def save(record: dict) -> None:
    """Append one incident result as one line of JSON."""
    RESULTS_FILE.parent.mkdir(exist_ok=True)
    with RESULTS_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
        