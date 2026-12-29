"""A small full-information policy tree. No online learning in the viewer."""
import argparse
import csv
import json
import random
import statistics
from pathlib import Path

from dependencies import BUILD, ROOT, ENGINE_REV
from native import build
from replay import SCENARIO, capture, measure, write

FIT = range(161, 417)
TEST = range(417, 545)
# -1 is the legal decision to take no action.
TIMES = [-1, 950, 1050, 1150, 1250, 1300, 1350, 1450, 1550, 1650, 1750, 1850]
DECISION = 900
MIN_LEAF = 24
DEPTH = 3
MODEL = ROOT / "benchmarks/policy-tree.json"


def features(frame):
    # Only positions and type IDs at the decision boundary. Neither seed nor future waves enter.
    if frame["t"] != DECISION:
        raise ValueError("policy needs the tick-900 snapshot")
    visible = [e for e in frame["enemies"] if 0 <= e[3] <= 760]
    central = [e for e in visible if 1 <= e[2] <= 3]
    near = [e for e in central if e[3] <= 690]
    return {
        "visible": len(visible), "central": len(central), "near": len(near),
        "front_x": min((e[3] for e in visible), default=761),
        "central_front_x": min((e[3] for e in central), default=761),
        "outer_front_x": min((e[3] for e in visible if e[2] in [0, 4]), default=761),
        "pogo": sum(e[1] == 18 for e in central),
        "football": sum(e[1] == 7 for e in central),
        "poles": sum(e[1] == 3 for e in central),
        "vehicles": sum(e[1] in (12, 22) for e in central),
    }


def observe(seeds):
    short = measure((seed, DECISION, 100, []) for seed in seeds)
    return [features(r["frames"][-1]) for r in short]


def best(gains):
    # Use the first candidate on ties, favoring no intervention.
    idx = max(range(len(TIMES)), key=lambda i: gains[i])
    return int(gains[idx]), TIMES[idx]


def fit(samples, depth=0):
    sums = [sum(g[i] for _, g in samples) for i in range(len(TIMES))]
    score, action = best(sums)
    node = {"n": len(samples), "tick": action}
    if depth >= DEPTH or len(samples) < 2 * MIN_LEAF:
        return node
    split = None
    for key in samples[0][0]:
        ordered = sorted(samples, key=lambda row: row[0][key])
        left = [0] * len(TIMES)
        for i, (obs, gains) in enumerate(ordered, 1):
            left = [a + b for a, b in zip(left, gains)]
            if i < MIN_LEAF or i > len(samples)-MIN_LEAF or obs[key] == ordered[i][0][key]:
                continue
            potential = max(left) + max(s-l for s, l in zip(sums, left))
            if potential > score:
                score = potential
                split = (key, obs[key], ordered[:i], ordered[i:])
    if split is not None:
        key, cut, l, r = split
        node.update(feature=key, cut=cut, left=fit(l, depth+1), right=fit(r, depth+1))
    return node


def predict(tree, obs):
    node = tree
    path = []
    while "feature" in node:
        key = node["feature"]
        use_left = obs[key] <= node["cut"]
        path.append([key, obs[key], "<=" if use_left else ">", node["cut"]])
        node = node["left" if use_left else "right"]
    return node["tick"], path


def actions(tick):
    return [] if tick < 0 else [[tick, 0, 2, 6]]


def choice(seed, obs=None):
    model = json.loads(MODEL.read_text())
    if model["revision"] != ENGINE_REV or model["scenario"] != SCENARIO:
        raise ValueError("policy provenance mismatch")
    ft = obs if obs is not None else observe([seed])[0]
    tick, path = predict(model["tree"], ft)
    plan = {"id": "tree", "label": "决策树 · "+("不投放" if tick < 0 else f"{tick/100:g} 秒"),
            "actions": actions(tick)}
    return plan, path, model["tree"]["tick"]


def paired(a, b):
    delta = [(x-y)/100 for x, y in zip(a, b, strict=True)]
    rng = random.Random(20261229)
    draws = sorted(sum(rng.choices(delta, k=len(delta)))/len(delta) for _ in range(4000))
    return dict(mean=round(statistics.mean(delta), 4), median=statistics.median(delta),
                wins=sum(x > 0 for x in delta), ties=delta.count(0), losses=sum(x < 0 for x in delta),
                interval=[round(draws[99], 4), round(draws[3899], 4)])


def train(out:Path):
    # Reset seeds before each counterfactual. Stride 0 suppresses all frame output.
    assert not (set(FIT) & set(TEST)) and min(t for t in TIMES if t>=0)>DECISION
    obs = observe(FIT)
    fit_runs = measure((s, 12000, 0, actions(t)) for s in FIT for t in TIMES)
    if any(r["result"] != "lost" for r in fit_runs):
        raise RuntimeError("censored trial; adjust the estimator before interpreting times")
    rows = []
    for i, f in enumerate(obs):
        scores = [r["ticks"] for r in fit_runs[i*len(TIMES):(i+1)*len(TIMES)]]
        rows.append((f, [v-scores[0] for v in scores]))
    tree = fit(rows)
    model = dict(revision=ENGINE_REV, scenario=SCENARIO, decision=DECISION, candidates=TIMES,
                 fit=[FIT.start, FIT.stop-1], minLeaf=MIN_LEAF, maxDepth=DEPTH, tree=tree)
    out.mkdir(exist_ok=True, parents=True)
    (out / "policy-tree.json").write_text(json.dumps(model, indent=2)+"\n")
    # Evaluation begins after the model and comparators have been frozen.
    predictions = [predict(tree, f)[0] for f in observe(TEST)]
    choices = {"tree": predictions, "fixed": [tree["tick"]]*len(TEST), "hold": [-1]*len(TEST)}
    records=[]
    values={}
    for label, schedule in choices.items():
        results = measure((s, 12000, 0, actions(t)) for s, t in zip(TEST, schedule, strict=True))
        values[label] = [r["ticks"] for r in results]
        for seed, tick, r in zip(TEST, schedule, results, strict=True):
            if r["result"] != "lost":
                raise RuntimeError("censored test trial")
            event = next((e for e in r["events"] if e["kind"] in ("plant", "reject")), None)
            records.append(dict(seed=seed, policy=label, tick=tick, survived=r["ticks"],
                                action=event["kind"] if event else "none", result=r["result"]))
    summary = {"test":[TEST.start, TEST.stop-1], "fixedTick":tree["tick"],
               "seconds":{k:round(statistics.mean(v)/100, 4) for k,v in values.items()},
               "treeVsFixed":paired(values["tree"],values["fixed"]),
               "treeVsHold":paired(values["tree"],values["hold"])}
    with (out / "policy-test.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    (out / "policy-results.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(json.dumps(summary, ensure_ascii=False))


def demo(seed):
    selected, path, fixed = choice(seed)
    pack = capture({"seed":seed, "limit":12000, "stride":10, "policies":[selected,
        {"id":"fixed","label":f"固定 {fixed/100:g} 秒","actions":actions(fixed)},
        {"id":"hold","label":"不投放","actions":[]}]})
    pack["runs"][0]["decision"] = {"t":DECISION, "path":path}
    return pack


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", type=int, help="replay this seed with the frozen tree instead of fitting")
    p.add_argument("--out", type=Path, default=BUILD/"policy")
    args = p.parse_args()
    build()
    if args.seed is None:
        train(args.out)
    else:
        write(demo(args.seed), args.out/f"tree-{args.seed}.json")
