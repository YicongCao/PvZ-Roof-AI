"""Score the deployed 380-tick lead estimator on traceable targets at shot time."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from itertools import groupby
import json
from pathlib import Path
import sys

from dependencies import ROOT
from evidence import lead_distance
from footage import confirmed_action, lines
from lead import HORIZON, nearest
from review import write_csv
from trials import compare


def family(kind):
    if kind == 18:
        return "pogo"
    if kind in (23, 32):
        return "giant"
    if kind in (12, 22):
        return "vehicle"
    return "other"


def measure(observations, confirmed, tables):
    # Choose a future observation by time alone, before looking for specific
    # survivors. Never infer a hit from an enemy's absence.
    pending = set(confirmed)
    stats = defaultdict(Counter)
    for _, frames in groupby(observations, key=lambda f: f["round"]):
        timeline = [(s["t"], s) for s in frames]
        for t, s in timeline:
            if s["seq"] not in pending:
                continue
            pending.remove(s["seq"])
            later, q = nearest(timeline, t+HORIZON)
            future = {}
            if abs(later-t-HORIZON) <= 55:
                future = {(e["key"], e["r"], e["type"]): e["x"] for e in q["enemies"]}
            targets = {e["key"]: e for e in s["enemies"]}
            seen, matched = set(), set()
            for key, track in s["aimTracks"]:
                e = targets[key]
                kind = e["type"]
                groups = ("all", family(kind))
                seen.update(groups)
                for group in groups:
                    stats[group]["candidates"] += 1
                x = future.get((key, e["r"], kind))
                if x is None:
                    continue
                matched.update(groups)
                actual = (e["x"]-x)*HORIZON/(later-t)
                table = tables["pogo" if kind == 18 else "lead"]
                slow = 0 if e["eat"] or e["frozen"] else table[f"*/{int(e['chilled'])}"]
                baseline = lead_distance(t, e, track, tables["lead"])
                model = lead_distance(t, e, track, table)
                for group in groups:
                    stats[group].update(paired=1, stationary=abs(actual), slowOnly=abs(actual-slow),
                                        baseModel=abs(actual-baseline), deployed=abs(actual-model))
            for group in seen:
                stats[group]["shots"] += 1
            for group in matched:
                stats[group]["matchedShots"] += 1
    if pending or stats["all"]["shots"] != len(confirmed):
        raise ValueError("Missing confirmed shot history")
    return stats


def results(name, stats):
    for group, row in sorted(stats.items()):
        counts = {k: row[k] for k in ("shots", "matchedShots", "candidates", "paired")}
        errors = {k+"MAE": round(row[k]/row["paired"], 3) if row["paired"] else None
                  for k in ("stationary", "slowOnly", "baseModel", "deployed")}
        yield dict(run=name, group=group, **counts, **errors)


def evaluate(folders):
    records = compare(folders)
    tables = {n: json.loads((ROOT/"benchmarks"/(n+".json")).read_text())["medians"]
              for n in ("lead", "pogo")}
    combined = defaultdict(Counter)
    for path, record in zip(folders, records):
        if (not record["shots"] or record["shots"] != record["recomputedShots"]
                or record["aimModel"] != "pogo"):
            raise ValueError("Expected complete shot histories with the pogo model")
        acks = {a["seq"]: a for a in lines(path/"receipts.ndjson")}
        confirmed = {a["seq"] for a in lines(path/"inputs.ndjson") if a["action"]["kind"] == "fire"
                     and confirmed_action(a, acks.get(a["seq"]))}
        if len(confirmed) != record["shots"]:
            raise ValueError("Inconsistent shots")
        stats = measure(lines(path/"observations.ndjson"), confirmed, tables)
        for group, row in stats.items():
            combined[group].update(row)
        yield from results(record["run"], stats)
    yield from results("combined", combined)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    rows = list(evaluate(args.folders))
    if args.out:
        with args.out.open("x", newline="") as f:
            write_csv(rows, f)
    else:
        write_csv(rows, sys.stdout)
