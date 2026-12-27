"""
Scores the benchmark: compares Jev and the baseline LLM against the answer key.

Run from the project root:

    python bench/score.py

How the restart decision works:
    restart_score >= threshold  ->  restart automatically
    restart_score <  threshold  ->  page a person

The threshold is chosen separately for each model on Batch A: the lowest value
that gives zero wrong restarts. It is then frozen and both models are scored on Batch B.
"""

import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUND_TRUTH = ROOT / "bench" / "ground_truth.csv"
DECISIONS = ROOT / "backend" / "results" / "decisions.jsonl"

# Price in USD per 1 million tokens: (input, output).
# Fill in real prices before reporting cost.
#   jev: check your TypeSafe console / pricing page
#   llm: use the PAID price of your Gemini model, even if you used the free tier,
#        so the comparison reflects real-world cost
PRICES = {
    "jev": (0.0, 0.0),
    "llm": (0.0, 0.0),
}

MODELS = ["jev", "llm"]


def load():
    with GROUND_TRUTH.open(encoding="utf-8") as f:
        truth = {row["incident_id"]: row for row in csv.DictReader(f)}

    results = {}
    with DECISIONS.open(encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if d["incident_id"] in truth:
                results[d["incident_id"]] = d  # keep the last record per incident

    return [(truth[i], results[i]) for i in truth if i in results]


def evaluate(rows, model, threshold):
    valid = [(t, d[model]) for t, d in rows if "error" not in d[model]]
    n = len(valid)
    if n == 0:
        return None

    correct = wrong_restart = auto_handled = unneeded_page = 0
    seconds = cost = 0.0
    p_in, p_out = PRICES[model]

    for truth, r in valid:
        if r["root_cause"] == truth["true_cause"]:
            correct += 1
        restart = r["restart_score"] >= threshold
        if restart and truth["correct_action"] == "page":
            wrong_restart += 1
        if restart and truth["correct_action"] == "restart":
            auto_handled += 1
        if not restart and truth["correct_action"] == "restart":
            unneeded_page += 1
        seconds += r["seconds"]
        cost += (r["input_tokens"] * p_in + r["output_tokens"] * p_out) / 1_000_000

    return {
        "incidents scored": n,
        "errors (no answer)": len(rows) - n,
        "root-cause accuracy": f"{100 * correct / n:.0f}%",
        "wrong restarts": wrong_restart,
        "handled without a person": f"{100 * auto_handled / n:.0f}%",
        "unneeded pages": unneeded_page,
        "avg seconds per alert": round(seconds / n, 2),
        "avg cost per alert (USD)": round(cost / n, 6),
    }


def pick_threshold(rows, model):
    """Lowest threshold (0.00 to 1.00, step 0.05) with zero wrong restarts."""
    for t in [i / 100 for i in range(0, 101, 5)]:
        result = evaluate(rows, model, t)
        if result and result["wrong restarts"] == 0:
            return t
    return 1.01  # never restart


def accuracy_by_fault(rows, model):
    total, correct = defaultdict(int), defaultdict(int)
    for truth, d in rows:
        r = d[model]
        if "error" in r:
            continue
        total[truth["fault"]] += 1
        if r["root_cause"] == truth["true_cause"]:
            correct[truth["fault"]] += 1
    return {f: f"{correct[f]}/{total[f]}" for f in sorted(total)}


def print_block(title, data):
    print(f"   {title}")
    for k, v in data.items():
        print(f"      {k:28} {v}")


def main():
    rows = load()
    batch_a = [x for x in rows if x[0]["batch"] == "A"]
    batch_b = [x for x in rows if x[0]["batch"] == "B"]
    print(f"Batch A: {len(batch_a)} incidents | Batch B: {len(batch_b)} incidents\n")

    if not batch_a:
        print("No Batch A results yet.")
        return

    for model in MODELS:
        t = pick_threshold(batch_a, model)
        print(f"== {model.upper()} | threshold chosen on Batch A: {t}")
        print_block("Batch A (tuning):", evaluate(batch_a, model, t))
        if batch_b:
            print_block("Batch B (final, held out):", evaluate(batch_b, model, t))
            print_block("Batch B root cause by fault:", accuracy_by_fault(batch_b, model))
        print()


if __name__ == "__main__":
    main()
