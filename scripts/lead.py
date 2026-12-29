"""Fit robust 380-tick horizontal lead from visible WASM tracks."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
import csv
import json
import math
from pathlib import Path
import statistics

from dependencies import BUILD, ROOT
from footage import lines

HORIZON = 380
COLUMNS = ["part", "type", "slow", "zone", "moved", "lead", "n"]


def nearest(track, value):
    i = bisect_left(track, value, key=lambda pair: pair[0])
    return min(track[max(i-1, 0):i+1], key=lambda pair: abs(pair[0]-value))


def samples(record, rounds):
    """Link a unit only within one round. Never extrapolate through a death."""
    tracks = defaultdict(list)
    for frame in lines(record / "observations.ndjson"):
        if frame["round"] not in rounds:
            continue
        for enemy in frame["enemies"]:
            if enemy["type"] in (16, 20) or enemy["x"] < 0:
                continue
            key = (frame["round"], enemy["key"], enemy["r"], enemy["type"])
            tracks[key].append((frame["t"], enemy))
    for (_, _, _, kind), track in tracks.items():
        last = -1000
        for t, e in track:
            if t-last < 70 or e["eat"] or e["frozen"] or e["x"] < 350:
                continue
            future, q = nearest(track, t+HORIZON)
            if abs(future-(t+HORIZON)) > 55:
                continue
            prev, p = nearest(track, t-100)
            moved = -1
            if 45 <= t-prev <= 155:
                moved = min(8, max(0, math.floor((p["x"]-e["x"])*20/(t-prev)+0.5)))
            delta = round((e["x"]-q["x"])*HORIZON/(future-t))
            if -5 <= delta <= 240:
                yield kind, int(e["chilled"]), int(e["x"]//150), moved, max(0, delta)
                last = t


def collect(root, dest, pogo=False):
    # Whole rounds, chosen before fitting. No trajectories shared between folds.
    count = Counter()
    series = [
            ("match04", "fit", range(2)), ("pilot03", "fit", range(4)),
            ("pilot03", "test", range(4, 5)), ("trial02", "test", range(1))]
    if pogo:
        series = [
            ("match08", "fit", range(5)), ("match09", "fit", range(4)),
            ("match10", "fit", range(11)), ("match11", "test", range(10)),
            ("match13", "test", range(5))]
    for name, part, rounds in series:
        folder = root / name
        ended = {(e["round"], e["flags"]) for e in lines(folder/"events.ndjson")
                 if e["kind"] == "flag"}
        if name != "match04" and (rounds[-1], (rounds[-1]+1)*2) not in ended:
            raise ValueError(f"{name} round not yet finished")
        count.update((part, *row) for row in samples(folder, rounds) if not pogo or row[0] == 18)
    dest.parent.mkdir(exist_ok=True, parents=True)
    with dest.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(COLUMNS)
        for row, n in sorted(count.items()):
            w.writerow([*row, n])


# More specific groups take priority when adequately represented.
def keys(kind, slow, zone, moved):
    yield f"{kind}/{slow}/{zone}/{moved}"
    yield f"{kind}/{slow}/*/{moved}"
    yield f"{kind}/{slow}/{zone}"
    yield f"{kind}/{slow}"
    yield f"*/{slow}/*/{moved}"
    yield f"*/{slow}"


def train(source, dest, baseline=None):
    groups = defaultdict(list)
    holdout = []
    n = 0
    with source.open() as f:
        for row in csv.DictReader(f):
            k, slow, zone, moved, lead, size = [int(row[c]) for c in COLUMNS[1:]]
            features = (k, slow, zone, moved)
            if row["part"] == "fit":
                n += size
                for key in keys(*features):
                    groups[key].extend([lead]*size)
            elif row["part"] == "test":
                holdout.extend([(features, lead)]*size)
            else:
                raise ValueError("Invalid partition")
    medians = {k: statistics.median(v) for k, v in groups.items() if len(v) >= 20}
    errors = defaultdict(list)
    old = json.loads(baseline.read_text())["medians"] if baseline else None
    for features, lead in holdout:
        pred = next(medians[k] for k in keys(*features) if k in medians)
        errors["stationary"].append(lead)
        errors["slow_only"].append(abs(lead-medians[f"*/{features[1]}"]))
        errors["model"].append(abs(pred-lead))
        if old:
            errors["original"].append(abs(next(old[k] for k in keys(*features) if k in old)-lead))
    model = {"horizon": HORIZON, "fit": n, "test": len(holdout),
             "mae": {k: round(statistics.mean(e), 3) for k, e in errors.items()},
             "medians": dict(sorted(medians.items()))}
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_text(json.dumps(model, indent=2)+"\n")
    print({k: v for k, v in model.items() if k != "medians"})
    return model


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--collect", type=Path, help="local guest runs root")
    ap.add_argument("--pogo", action="store_true", help="fit the optional pogo-only correction")
    ap.add_argument("--out", type=Path, default=BUILD/"lead")
    args = ap.parse_args()
    name = "pogo" if args.pogo else "lead"
    data = ROOT/"benchmarks"/(name+"-samples.csv")
    if args.collect:
        data = args.out/data.name
        collect(args.collect, data, args.pogo)
    train(data, args.out/(name+".json"), ROOT/"benchmarks/lead.json" if args.pogo else None)
