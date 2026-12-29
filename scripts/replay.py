"""Convert tick-stamped policy actions to deterministic, versioned replay files."""
import argparse
import json
import re
import subprocess
from pathlib import Path

from dependencies import ENGINE_REV, ROOT
from native import PROGRAM, build

DECK = [2, 33, 32, 1, 3, 17, 20, 39, 30, 34]
SCENARIO = "roof-pults-v1"
MAX_REPLAY_BYTES = 16 * 1024 * 1024


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"expected an integer in {low}..{high}, received {value!r}")
    return value


def check_plan(plan):
    if not isinstance(plan, dict):
        raise ValueError("plan must be a JSON object")
    integer(plan.get("seed"), 0, 2**32 - 1)
    limit = integer(plan.get("limit"), 1, 12000)
    integer(plan.get("stride"), 5, 100)
    policies = plan.get("policies")
    if not isinstance(policies, list) or not 1 <= len(policies) <= 8:
        raise ValueError("expected 1 to 8 policies")
    seen = set()
    for p in policies:
        if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not re.fullmatch(
                r"[a-zA-Z0-9_-]{1,40}", p["id"]) or p["id"] in seen:
            raise ValueError("policy IDs must be unique, 1 to 40 ASCII characters")
        seen.add(p["id"])
        if (not isinstance(p.get("label"), str) or not p["label"].strip()
                or re.search(r"[\x00-\x1f\x7f]", p["label"])
                or len(p["label"].encode("utf-16-le"))>80):
            raise ValueError("missing or oversized policy label")
        actions = p.get("actions")
        if not isinstance(actions, list) or len(actions) > 1200:
            raise ValueError("invalid action list")
        previous = -1
        for a in actions:
            if not isinstance(a, list) or len(a) != 4:
                raise ValueError("expected [tick, slot, row, col]")
            t, slot, r, c = a
            previous = integer(t, previous + 1, limit - 1)
            integer(slot, 0, 9)
            integer(r, 0, 4)
            integer(c, 0, 8)


def measure(trials):
    """Input: iterable of (seed, limit, sample_stride, actions). Stride 0 = results only."""
    rows = []
    for seed, limit, stride, actions in trials:
        fields = [seed, limit, stride, len(actions)]
        for action in actions:
            fields.extend(action)
        rows.append(" ".join(map(str, fields)))
    response = subprocess.run([str(PROGRAM)], input="\n".join(rows) + "\n",
                              text=True, capture_output=True)
    if response.returncode:
        raise RuntimeError(response.stderr.strip() or f"native exit {response.returncode}")
    lines = response.stdout.splitlines()
    if len(lines) != len(rows):
        raise RuntimeError("incomplete simulator output")
    return [json.loads(line) for line in lines]


def capture(plan):
    check_plan(plan)
    pack = {
        "format": "pvz-roof-replay", "version": 1,
        "engine": "FinBird/PvZ-Emulator", "revision": ENGINE_REV, "mode": "survival_roof",
        "scenario": SCENARIO, "tickHz": 100, "deck": DECK,
        "seed": plan["seed"], "stride": plan["stride"], "limit": plan["limit"], "runs": [],
    }
    for p in plan["policies"]:
        trace, = measure([(plan["seed"], plan["limit"], plan["stride"], p["actions"])])
        pack["runs"].append({**{k: p[k] for k in ["id", "label", "actions"]}, **trace})
    return pack


def encode(pack):
    data = json.dumps(pack, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    if len(data) > MAX_REPLAY_BYTES:
        raise ValueError("replay exceeds 16 MiB, increase stride or split policies")
    return data


def write(pack, dest):
    data = encode(pack)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    for run in pack["runs"]:
        print(f'{run["id"]:<16} {run["ticks"] / 100:.2f}s {run["result"]}, {len(run["frames"])} frames')
    print(f"{dest} ({len(data)} bytes)")


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("plan", type=Path, nargs="?", default=ROOT / "examples/paired.json")
    arg.add_argument("--seed", type=int)
    arg.add_argument("-o", "--out", type=Path, default=ROOT / "runs/paired.json")
    arg.add_argument("--force", action="store_true", help="replace an existing output")
    args = arg.parse_args()
    if args.out.resolve() == args.plan.resolve() or args.out.suffix.lower() != ".json":
        arg.error("select a separate .json output path")
    if args.out.exists() and not args.force:
        arg.error("output already exists. Use --force to replace it")
    spec = json.loads(args.plan.read_text(encoding="utf-8"))
    if args.seed is not None:
        spec["seed"] = args.seed
    check_plan(spec)
    build()
    write(capture(spec), args.out)
