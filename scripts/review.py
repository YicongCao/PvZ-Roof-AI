"""Summarize actual per-flag controller evidence. Read-only, including during play."""
import argparse
import csv
from collections import Counter
from pathlib import Path
import sys

from footage import lines, confirmed_action


def moves(folder, comparisons=None):
    """Only confirmed board interactions, in the same wall clock as the film."""
    remaining = dict(comparisons or {})
    receipts = {}
    for row in lines(folder/"receipts.ndjson"):
        if row["seq"] in receipts:
            raise ValueError("Duplicate action receipt")
        receipts[row["seq"]] = row
    result = []
    for row in lines(folder/"inputs.ndjson"):
        a, ms = row["action"], row["ms"]
        ack = receipts.get(row["seq"])
        if not confirmed_action(row, ack) or a["kind"] not in ("plant", "fire", "shovel"):
            continue
        if ack["ms"] < ms or (result and result[-1]["ack"] > ms):
            raise ValueError("Inconsistent action clock")
        if a["r"] not in range(5) or a["c"] not in range(9):
            raise ValueError("Action outside roof board")
        if a["kind"] == "fire" and (a["target"] not in range(5) or not 0 <= a["x"] < 800):
            raise ValueError("Invalid shot target")
        result.append(dict(ms=ms, ack=ack["ms"], kind=a["kind"], r=a["r"], c=a["c"],
                           type=a.get("type", -1), why=a.get("why", ""),
                           target=a.get("target", -1), x=a.get("x", -1)))
        if comparisons is not None and a["kind"] == "fire":
            ref = remaining.pop(row["seq"], None)
            if not ref or ref[:3] != (ms, a["target"], a["x"]) or ref[3] not in range(800):
                raise ValueError("Shot has no matching stationary reference")
            result[-1]["staticX"] = ref[3]
    if remaining:
        raise ValueError("Stationary reference without a confirmed shot")
    return result


def rows(folder):
    events = list(lines(folder/"events.ndjson"))
    flags = [e for e in events if e["kind"] == "flag"]
    if not flags or [e["flags"] for e in flags] != list(range(len(flags))):
        raise ValueError("Missing completed-flag observations")
    if flags[0]["round"] or flags[0]["wave"]:
        raise ValueError("Missing standard start")
    receipts = {e["seq"]: e for e in lines(folder/"receipts.ndjson")}
    actions = list(lines(folder/"inputs.ndjson"))
    # Each selection phase has no board snapshots. Use the final active
    # observation before each flag change, and record the measurement lag.
    obs = iter(lines(folder/"observations.ndjson"))
    state = next(obs, None)
    prev, first = None, None
    index, result = 0, []
    for event in flags[1:]:
        ms = event["ms"]
        while state and state["ms"] <= ms:
            if state["mode"] != 15:
                raise ValueError("Unexpected game mode")
            if prev and (state["ms"] <= prev["ms"] or state["round"] < prev["round"] or
                         state["round"] == prev["round"] and state["t"] < prev["t"]):
                raise ValueError("Non-monotone game observations")
            if first is None:
                first = state
            prev, state = state, next(obs, None)
        if not prev or prev["round"] != (event["flags"]-1)//2:
            raise ValueError("Missing pre-flag state")
        confirmed, why = Counter(), Counter()
        attempts = 0
        while index < len(actions) and actions[index]["ms"] < ms:
            act = actions[index]
            attempts += 1
            if confirmed_action(act, receipts.get(act["seq"])):
                confirmed[act["action"]["kind"]] += 1
                why[act["action"].get("why")] += 1
            index += 1
        plants = Counter(p["type"] for p in prev["plants"])
        result.append(dict(flags=event["flags"], wallMs=ms, videoMs=round(ms/5),
                           sampleLagMs=ms-prev["ms"], sun=prev["sun"], mowers=len(prev["mowers"]),
                           twins=plants[41], iceMelons=plants[44], cannons=plants[47], armor=plants[30],
                           attempts=attempts, confirmed=sum(confirmed.values()),
                           collect=confirmed["collect"], planted=confirmed["plant"],
                           fired=confirmed["fire"], predicted=why["predicted impact"],
                           tree=why["timing tree"], wake=why["wake before flag"]))
    if first and (first["flags"] or first["sun"] != 50 or len(first["mowers"]) != 5
                  or sorted((p["r"], p["c"], p["type"]) for p in first["plants"]) !=
                  [(r, c, 33) for r in range(5) for c in range(3)]):
        raise ValueError("Initial observation is not the standard roof opening")
    return result


def write_csv(records, f):
    if not records:
        return
    output = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
    output.writeheader()
    output.writerows(records)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    data = rows(args.folder)
    if args.out:
        with args.out.open("x", newline="", encoding="utf-8") as f:
            write_csv(data, f)
    else:
        write_csv(data, sys.stdout)
