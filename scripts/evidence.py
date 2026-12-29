"""Replay the WASM controller's decisions with the original Python training code."""
import argparse
import json
import math
import re
from itertools import pairwise
from pathlib import Path

from dependencies import ROOT
from footage import confirmed_action, digest, lines, verify
from lead import keys
from policy import predict
from review import write_csv


def blank(key):
    return dict(round=key[0]+1, wave=key[1], videoMs=None, observed=None, visible=None,
                central_front_x=None, front_x=None, pogo=None, tick=None, due=None,
                attempts=0, confirmed=0, firstActionVideoMs=None,
                predictedShots=0, confirmedShots=0, recomputedShots=0, changedAimMin=0, firstChangedVideoMs=None,
                firstChangedX=None, firstStaticX=None)


def stationary_targets(state, a, pogo):
    """Keep the launch time and target row fixed. Remove only predicted displacement."""
    return targets_for(state, a, pogo, None)


def lead_distance(t, e, track, table):
    if (not track or track[-1] != [t, e["x"]] or track[0][0] < t-155
            or any(q[0] < p[0] for p, q in pairwise(track))):
        raise ValueError("Invalid pre-shot history")
    if e["eat"] or e["frozen"]:
        return 0
    at, x = min(track, key=lambda p: abs(100-(t-p[0])))
    dt = t-at
    moved = -1
    if 45 <= dt <= 155:
        moved = min(8, max(0, math.floor((x-e["x"])*20/dt+0.5)))
    buckets = keys(e["type"], int(e["chilled"]), math.floor(e["x"]/150), moved)
    return next(table[k] for k in buckets if k in table)


def targets_for(state, a, pogo, tables):
    row = a["target"]
    if "rescue" in a:
        side = [e for e in state["enemies"] if e["key"] == a["rescue"] and e["type"] == 18
                and e["object"] and not e["frozen"] and e["r"] == row and 90 <= e["x"] <= 490]
        if (not pogo or row not in range(5) or len(side) != 1 or a.get("pair") or a.get("guard")
                or a["x"] not in range(88, 557, 4)
                or a["y"] != 110+85*row+20*max(0,4-(a["x"]-87)//80)):
            raise ValueError("Invalid pogo intercept")
        enemy, = side
        lead = 0 if enemy["chilled"] else 55
        if tables is not None:
            if len(state["aimTracks"]) != 1 or state["aimTracks"][0][0] != enemy["key"]:
                raise ValueError("Missing pogo history")
            lead += lead_distance(state["t"],enemy,state["aimTracks"][0][1],tables["pogo"])
        return {max(88,4*math.floor((enemy["x"]+64-lead)/4+0.5))}
    if row not in (1, 3) or a["x"] not in range(460, 777, 4):
        raise ValueError("Invalid cannon target")
    side = [e for e in state["enemies"]
            if abs(e["r"]-row) <= 1 and e["x"] >= 410 and e["type"] not in (20, 24)]
    if not side:
        raise ValueError("Shot without a target")
    if tables is not None:
        tracks = dict(state["aimTracks"])
        if (set(tracks) != {e["key"] for e in side} or len(tracks) != len(state["aimTracks"])
                or not 0 <= state["aimAge"] <= state["t"]):
            raise ValueError("Inconsistent pre-shot observations")
    if not a.get("pair"):
        side.sort(key=lambda e: e["x"])
    points = []
    for e in side:
        k, x = e["type"], e["x"]
        if tables is not None:
            table = tables["pogo" if pogo and k == 18 else "lead"]
            x -= lead_distance(state["t"], e, tracks[e["key"]], table)
        giant, vehicle = k in (23, 32), k in (12, 22)
        center = x+(45 if giant else 76 if vehicle else 78 if k == 7 else 57)
        reach = (62 if giant else 76 if vehicle else 21)+(108 if e["r"] == row else 90)
        weight = 1+min(1800, e["hp"]+e["helmet"]+e["shield"])/600
        if giant or vehicle or k == 15:
            weight += 9
        if k in (7, 18, 21):
            weight += 4
        if pogo and k == 18 and not e["frozen"] and e["x"] < 720:
            protected = any(m["state"] == 1 and m["r"] == e["r"] for m in state["mowers"])
            weight += 18 if protected else 50
            if not e["chilled"]:
                weight *= 1.5
                reach -= 60
        points.append((center, reach, weight * (2 if x < 525 else 1)))

    def score(x):
        result = 0
        for center, reach, weight in points:
            ratio = abs(center-(x-7))/reach
            if ratio < 1:
                result += weight*(1-0.45*ratio*ratio)
        return result

    target = max(range(460, 777, 4), key=score)
    if a.get("guard"):
        rows = {p["r"] for p in state["plants"] if p["type"] == 47 and p["c"] == 5}
        threats = [e["x"] for e in side if e["r"] in rows and e["x"] <= 625
                   and (e["type"] != 16 or not e["air"])
                   and (e["eat"] or e["hp"]+e["helmet"]+e["shield"] >= 160)]
        if not threats or a.get("pair"):
            raise ValueError("Missing forward threat")
        target = min(target, max(580, 4*math.floor((min(threats)+96)/4)))
    if a.get("pair"):
        if a["x"] not in range(640, 765, 4):
            raise ValueError("Invalid paired shot")
        # Sparse snapshots do not always identify the first observed tick of
        # a wave. Count a change only if neither legal clamp explains the aim.
        floors = (640, 720) if "aimAge" not in state else (720 if state["aimAge"] <= 230 else 640,)
        limit = 764
        if "limit" in a:
            fast = [e["x"] for e in side if e["type"] == 18 and e["object"]
                    and not e["chilled"] and not e["frozen"]]
            if pogo and fast:
                limit = max(680,min(720,4*math.floor((min(fast)-56)/4)))
            if limit != a["limit"]:
                raise ValueError("Invalid pogo aim bound")
        if "vault" in a:
            front = {p["r"] for p in state["plants"] if p["c"] == 5 and p["type"] == 47}
            pots = {p["r"] for p in state["plants"] if p["c"] == 7 and p["type"] == 33}
            vault = any(e["type"] == 3 and not e["frozen"] and e["x"] <= 716 and e["r"] in front
                        and (e["phase"] != 11 or e["r"] in pots) for e in side)
            if a["vault"] is not vault:
                raise ValueError("Invalid vault exposure")
            if vault:
                limit = min(limit, 668)
        return {min(limit, max(floor, target)) for floor in floors}
    return {target}


def infer(model, decisions):
    previous = (-1, -1)
    result = {}
    for d in decisions:
        key = d["round"], d["wave"]
        if key <= previous or not 1 <= key[1] <= 20:
            raise ValueError("Repeated or out-of-order decision")
        previous = key
        x = d["observation"]
        if (set(x) != {"pogo", "visible", "front_x", "central_front_x"} or
                not 0 <= x["pogo"] <= x["visible"] or
                not 0 <= x["front_x"] <= x["central_front_x"] <= 761):
            raise ValueError("Invalid model feature")
        tick, path = predict(model["tree"], x)
        if tick != d["tick"] or path != d["path"]:
            raise ValueError("Recorded policy does not match learned tree")
        if (tick < 0) != (d["due"] is None) or (tick >= 0 and d["due"]-d["observed"] > tick-model["decision"]):
            raise ValueError("Invalid timing window")
        result[key] = blank(key)
        result[key].update(videoMs=round(d["ms"]/5), observed=d["observed"], **x, tick=tick, due=d["due"])
    return result


def bind(row, event, confirmed):
    a = event["action"]
    if a["why"] == "predicted impact":
        if a["kind"] != "fire":
            raise ValueError("Expected a shot")
        row["predictedShots"] += 1
        row["confirmedShots"] += int(confirmed)
    elif a["why"] == "timing tree":
        if ((a["kind"], a["type"], a["r"], a["c"]) != ("plant", 2, 2, 6)
                or any(a[k] != row[k] for k in ("tick", "observed", "due"))
                or row["due"] is None or not 0 <= event["t"]-row["due"] <= 150):
            raise ValueError("Action does not follow the model decision")
        row["attempts"] += 1
        row["confirmed"] += int(confirmed)
        if row["firstActionVideoMs"] is None:
            row["firstActionVideoMs"] = round(event["ms"]/5)


def decisions(folder, comparisons=None):
    manifest = json.loads((folder/"run.json").read_text())
    models = ["benchmarks/policy-tree.json", "benchmarks/lead.json"]
    if manifest.get("aimModel") == "pogo":
        models.append("benchmarks/pogo.json")
    for name in models:
        if manifest["sources"][name] != digest(ROOT/name):
            raise ValueError("Model changed since recording")
    model = json.loads((ROOT/"benchmarks/policy-tree.json").read_text())
    tables = {Path(n).stem: json.loads((ROOT/n).read_text())["medians"] for n in models[1:]}
    pogo = manifest.get("aimModel") == "pogo"
    version = re.fullmatch(r"roof-v(\d+)\.(\d+)", manifest["policy"])
    needs_tracks = version and tuple(map(int, version.groups())) >= (1, 6)
    needs_vault = version and tuple(map(int, version.groups())) >= (1, 15)
    rows = infer(model, lines(folder/"decisions.ndjson"))
    acks = {r["seq"]: r for r in lines(folder/"receipts.ndjson")}
    observations = iter(lines(folder/"observations.ndjson"))
    state = next(observations, None)
    for e in lines(folder/"inputs.ndjson"):
        a = e["action"]
        if a.get("why") not in ("timing tree", "predicted impact"):
            continue
        while state and state["seq"] < e["seq"]:
            state = next(observations, None)
        if not state or any(state[k] != e[k] for k in ("seq", "t", "ms", "round", "wave", "sun")):
            raise ValueError("Missing action observation")
        if a["kind"] == "fire" and not any(
            p["r"] == a["r"] and p["c"] == a["c"] and p["type"] == 47 and p["state"] == 37
            for p in state["plants"]):
            raise ValueError("Shot without a ready launcher")
        if a["kind"] == "plant" and state["cards"][a["slot"]]["type"] != 2:
            raise ValueError("Incorrect card")
        key = e["round"], e["wave"]
        # A shot can precede the timing decision, or happen on a short wave
        # without a decision. These are accounted for separately below.
        if key not in rows:
            if a["why"] != "predicted impact":
                raise ValueError("Missing timing decision")
            rows[key] = blank(key)
        confirmed = confirmed_action(e, acks.get(e["seq"]))
        row = rows[key]
        bind(row, e, confirmed)
        if a["kind"] == "fire" and confirmed:
            if a.get("pair") and needs_vault and "vault" not in a:
                raise ValueError("Missing vault check")
            traced = "aimTracks" in state or needs_tracks
            if traced:
                if "aimTracks" not in state or targets_for(state, a, pogo, tables) != {a["x"]}:
                    raise ValueError(f"Incorrect motion-based aim at action {e['seq']}")
                row["recomputedShots"] += 1
            targets = stationary_targets(state, a, pogo)
            if comparisons is not None and traced:
                if len(targets) != 1 or e["seq"] in comparisons:
                    raise ValueError("Ambiguous stationary reference")
                comparisons[e["seq"]] = (e["ms"], a["target"], a["x"], next(iter(targets)))
            if a["x"] not in targets:
                row["changedAimMin"] += 1
                if row["firstChangedVideoMs"] is None:
                    row.update(firstChangedVideoMs=round(e["ms"]/5), firstChangedX=a["x"],
                               firstStaticX="/".join(map(str, sorted(targets))))
    return [rows[k] for k in sorted(rows)]


def checked(folder, comparisons=None):
    run, _, _ = verify(folder)
    report = json.loads((folder/"verification.json").read_text())
    if run["result"] != "goal" or report["updates"] or any(report[k] != v for k, v in run.items()):
        raise ValueError("Expected a completed frozen-policy match")
    if any(run.get(k) != v for k, v in json.loads((folder/"run.json").read_text()).items()):
        raise ValueError("Source manifest changed")
    for f in ("decisions.ndjson", "inputs.ndjson", "receipts.ndjson", "observations.ndjson",
              "summary.json", "events.ndjson", "frames.csv"):
        if digest(folder/f) != report["sha256"][f]:
            raise ValueError("Recording changed: "+f)
    data = decisions(folder, comparisons)
    tree = report["timingTree"]
    if (sum(r["observed"] is not None for r in data) != tree["proposals"]
            or sum(r["attempts"] for r in data) != tree["actions"]
            or sum(r["confirmed"] for r in data) != tree["confirmed"]
            or sum(r["confirmedShots"] for r in data) != report["confirmed"].get("fire", 0)):
        raise ValueError("Model evidence disagrees with footage receipts")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = checked(args.folder)
    if args.out:
        with args.out.open("x", newline="", encoding="utf-8") as f:
            write_csv(result, f)
    print("Recomputed tree paths:", sum(r["observed"] is not None for r in result))
    print("Confirmed timed actions:", sum(r["confirmed"] for r in result))
    print("Confirmed prediction-based shots:", sum(r["confirmedShots"] for r in result))
    print("Independently recomputed aim:", sum(r["recomputedShots"] for r in result))
    print("Different from stationary targeting (lower bound):", sum(r["changedAimMin"] for r in result))
