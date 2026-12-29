"""Compare complete, fixed-controller attempts against the same WASM engine."""
from argparse import ArgumentParser
from collections import Counter, deque
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from dependencies import ROOT
from evidence import decisions
from footage import confirmed_action, lines, verify
from review import rows, write_csv


REQUIRED = {"live/"+s+".mjs" for s in (
    "browser", "capture", "input", "lead", "observe", "policy", "run", "sampling", "tactics", "timing"
)} | {"benchmarks/policy-tree.json", "benchmarks/lead.json"}
CORRECTION = "benchmarks/pogo.json"


@cache
def committed_hash(rev, path):
    p = subprocess.run(["git", "show", rev+":"+path], cwd=ROOT,
                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return sha256(p.stdout).hexdigest() if p.returncode == 0 else None


@cache
def history():
    # Earliest commit in this branch whose recorded files all match.
    return subprocess.check_output(["git", "rev-list", "--reverse", "HEAD", "--",
                                    *sorted(REQUIRED | {CORRECTION})], cwd=ROOT, text=True).split()


def revision(manifest):
    sources = manifest["sources"]
    if set(sources) not in (REQUIRED, REQUIRED | {CORRECTION}) or (
            manifest.get("aimModel") == "pogo" and CORRECTION not in sources):
        raise ValueError("Unexpected controller source set")
    paths = sorted(sources, key=lambda p: (p != "live/policy.mjs", p))
    for rev in history():
        if all(committed_hash(rev, p) == sources[p] for p in paths):
            return rev
    raise ValueError("Controller does not match local Git history")


def trial(folder):
    run, events, flags = verify(folder)
    start = json.loads((folder/"run.json").read_text())
    if (run["target"] != 50 or run["result"] not in {"lost", "goal"}
            or any(e["kind"] in {"error", "stall", "dev-version"} for e in events)
            or events[-1]["kind"] != "summary"
            or any(events[-1].get(k) != v for k, v in run.items())
            or any(run.get(k) != v for k, v in start.items())):
        raise ValueError(f"Expected a completed, unchanged controller in {folder.name}")
    exits = [e for e in events if e["kind"]=="exit" and e["scene"]==4]
    if run["result"] == "lost" and len(exits) != 1:
        raise ValueError("Missing loss screen")
    end = exits[0] if run["result"] == "lost" else flags[-1]
    final, = deque(lines(folder/"observations.ndjson"), maxlen=1)
    if (final["mode"] != 15 or final["scene"] != 3 or final["ms"] > end["ms"]
            or final["flags"] not in (run["highest"], run["highest"]-1)):
        raise ValueError("Missing final board observation")
    trace = rows(folder)
    if len(trace) != run["highest"]:
        raise ValueError("Flag report mismatch")
    model = decisions(folder)
    return dict(run=folder.name, policy=run["policy"], formation=run.get("formation", "classic"),
                aimModel=run.get("aimModel","classic"), result=run["result"], flags=run["highest"],
                flagWallMs=flags[-1]["ms"], peakCannonsAtFlag=max((r["cannons"] for r in trace),default=0),
                sunAtFlag=trace[-1]["sun"] if trace else None,
                cannonsAtFlag=trace[-1]["cannons"] if trace else None,
                mowersAtFlag=trace[-1]["mowers"] if trace else None,
                lastRound=final["round"]+1, lastWave=final["wave"], lastLagMs=end["ms"]-final["ms"],
                lastSun=final["sun"], lastCannons=sum(p["type"]==47 for p in final["plants"]),
                lastMowers=len(final["mowers"]),
                treeActions=sum(r["confirmed"] for r in model),
                shots=sum(r["confirmedShots"] for r in model),
                changedAimMin=sum(r["changedAimMin"] for r in model),
                recomputedShots=sum(r["recomputedShots"] for r in model),
                frames=run["stats"]["frames"], repeated=run["stats"]["repeated"],
                commit=revision(start), engine=run["engine"])


def compare(folders):
    records = [trial(path) for path in folders]
    if not records or len({r["engine"] for r in records}) != 1:
        raise ValueError("Expected one engine")
    if len({r["run"] for r in records}) != len(records):
        raise ValueError("Duplicate trial")
    return records


def wave_rows(folder, record):
    """Retain the final round of each loss and all rounds of successful references."""
    first = 1 if record["result"] == "goal" else int(record["lastRound"])
    last = int(record["lastRound"]), int(record["lastWave"])
    acks = {}
    for a in lines(folder/"receipts.ndjson"):
        if a["seq"] in acks:
            raise ValueError("Duplicate receipt")
        acks[a["seq"]] = a
    shots = Counter((a["round"]+1, a["wave"]) for a in lines(folder/"inputs.ndjson")
                    if a["action"]["kind"] == "fire" and confirmed_action(a, acks.get(a["seq"])))
    if sum(shots.values()) != int(record["shots"]):
        raise ValueError("Shot total differs from trial")
    snapshots = {}
    for s in lines(folder/"observations.ndjson"):
        key = s["round"]+1, s["wave"]
        if key[0] < first:
            continue
        if s["mode"] != 15 or s["scene"] != 3 or (snapshots and key < next(reversed(snapshots))):
            raise ValueError("Unexpected board in round comparison")
        snapshots[key] = dict(run=record["run"], round=key[0], wave=key[1], sampleMs=s["ms"],
                              sun=s["sun"], cannons=sum(p["type"] == 47 for p in s["plants"]),
                              mowers=len(s["mowers"]), shots=shots[key])
    required = [(r, w) for r in range(first, last[0]+1) for w in range(21) if (r, w) <= last]
    if list(snapshots) != required:
        raise ValueError("Missing wave observation")
    if any(snapshots[last][k] != int(record["last"+k.capitalize()]) for k in ("sun", "cannons", "mowers")):
        raise ValueError("Terminal observation differs from trial")
    return list(snapshots.values())


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--waves", type=Path, help="write a second CSV comparing final rounds")
    args = parser.parse_args()
    result = compare(args.folders)
    if args.waves:
        waves = [r for path, record in zip(args.folders, result) for r in wave_rows(path, record)]
        with args.waves.open("x", newline="") as f:
            write_csv(waves, f)
    if args.out:
        with args.out.open("x", newline="") as f:
            write_csv(result, f)
    else:
        write_csv(result, sys.stdout)
