"""Compare complete, fixed-controller attempts against the same WASM engine."""
from argparse import ArgumentParser
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from dependencies import ROOT
from evidence import decisions
from footage import verify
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
    if run["result"] == "lost" and not any(e["kind"] == "exit" and e["scene"] == 4 for e in events):
        raise ValueError("Missing loss screen")
    trace = rows(folder)
    if len(trace) != run["highest"]:
        raise ValueError("Flag report mismatch")
    model = decisions(folder)
    return dict(run=folder.name, policy=run["policy"], formation=run.get("formation", "classic"),
                aimModel=run.get("aimModel","classic"), result=run["result"], flags=run["highest"],
                flagWallMs=flags[-1]["ms"], peakCannonsAtFlag=max((r["cannons"] for r in trace),default=0),
                mowersAtFlag=trace[-1]["mowers"] if trace else None,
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


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = compare(args.folders)
    if args.out:
        with args.out.open("x", newline="") as f:
            write_csv(result, f)
    else:
        write_csv(result, sys.stdout)
