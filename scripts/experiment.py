"""Fit one fixed action time on disjoint seeds. Persist complete paired results."""
import csv
import json
import statistics
from pathlib import Path

from dependencies import BUILD, ENGINE_REV
from native import build
from replay import measure

FIT = range(33, 97)
TEST = range(97, 161)
TIMES = list(range(600, 2001, 50))
REFERENCE = 1300
LIMIT = 12000


def batch(seeds, timings, split):
    keys = [(t, s) for t in timings for s in seeds]
    results = measure((s, LIMIT, 0, [] if t < 0 else [[t, 0, 2, 6]]) for t, s in keys)
    rows = []
    for (time, seed), r in zip(keys, results, strict=True):
        event = next((e for e in r["events"] if e["kind"] in ("plant", "reject")), None)
        if event and bool(event["args"][3]) != (event["kind"] == "plant"):
            raise AssertionError(f"mask and action disagree: {seed}, {time}")
        rows.append({"split": split, "seed": seed, "tick": time, "result": r["result"],
                     "survived": r["ticks"],
                     "action": event["kind"] if event else "ignored" if time >= 0 else "none"})
    return rows


def stats(rows, tick):
    r = [x for x in rows if x["tick"] == tick]
    seconds = [x["survived"] / 100 for x in r]
    return {"tick": tick, "n": len(r), "mean": round(statistics.mean(seconds), 4),
            "median": round(statistics.median(seconds), 4),
            "reject": sum(x["action"] == "reject" for x in r),
            "ignored": sum(x["action"] == "ignored" for x in r),
            "censored": sum(x["result"] != "lost" for x in r)}


def compare(rows, tick, reference):
    def series(action):
        return {r["seed"]: r["survived"] for r in rows if r["tick"] == action}
    a, b = series(tick), series(reference)
    assert a.keys() == b.keys()
    delta = [(a[s] - b[s]) / 100 for s in a]
    return {"reference": reference, "win": sum(d > 0 for d in delta),
            "draw": delta.count(0), "loss": sum(d < 0 for d in delta),
            "meanDelta": round(statistics.mean(delta), 4),
            "medianDelta": round(statistics.median(delta), 4)}


def run(folder: Path):
    assert not set(FIT).intersection(TEST)
    train = batch(FIT, TIMES + [-1], "fit")
    # Earlier deployment wins exact ties. No test seed is simulated until selection is frozen.
    selected = max(TIMES, key=lambda tick: sum(r["survived"] for r in train if r["tick"] == tick))
    test_times = list(dict.fromkeys([-1, REFERENCE, 1550, selected]))
    test = batch(TEST, test_times, "test")
    summary = {"revision": ENGINE_REV, "fixture": "roof-pults-v1", "selected": selected,
               "fit": [stats(train, t) for t in TIMES + [-1]],
               "test": [stats(test, t) for t in test_times],
               "paired": [compare(test, selected, ref) for ref in [-1, REFERENCE, 1550]]}
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "paired-results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(train[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(train + test)
    (folder / "experiment.json").write_text(json.dumps(summary, indent=2) + "\n")
    (folder / "selected-plan.json").write_text(json.dumps({
        "seed": TEST.start, "limit": LIMIT, "stride": 10,
        "policies": [{"id": "fit", "label": f"选时策略 {selected / 100:g} 秒",
                      "actions": [[selected, 0, 2, 6]]},
                     {"id": "reference", "label": "固定 13 秒", "actions": [[REFERENCE, 0, 2, 6]]},
                     {"id": "hold", "label": "不投放", "actions": []}],
    }, indent=2, ensure_ascii=False) + "\n")
    print("fit:", stats(train, selected))
    print("test:", summary["test"])
    print("paired:", summary["paired"])
    return summary


if __name__ == "__main__":
    build()
    run(BUILD / "experiments")
