"""Prepare a verified local MP4 and a data-only, portable chapter index."""
from argparse import ArgumentParser
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile

from dependencies import ROOT
from evidence import checked
from footage import digest, verify, witness
from review import moves, rows, write_csv

INDEX = ROOT / "benchmarks" / "wasm.json"
VIDEOS = ROOT / "Videos"


def copy_film(src, dest):
    # A full game can occupy several GiB. APFS clones share disk blocks
    # until edited, with an independent inode for the viewer's copy.
    if sys.platform == "darwin":
        subprocess.run(["/bin/cp", "-c", src.resolve(), dest.resolve()], check=True)
    else:
        shutil.copyfile(src, dest)


def write_index(folder):
    run, events, flags = verify(folder)
    if run["result"] != "goal" or run["highest"] % 2:
        raise ValueError("Select a completed whole-round recording")
    index = json.loads((folder / "verification.json").read_text())
    if any(index[key] != value for key, value in run.items()):
        raise ValueError("Run manifest changed")
    name = f"roof-{run['highest']:02d}-flags-5x.mp4"
    for path in ("checkpoints.json", "events.ndjson", "frames.csv", "inputs.ndjson",
                 "receipts.ndjson", "observations.ndjson", "summary.json", name):
        if digest(folder / path) != index["sha256"][path]:
            raise ValueError(f"{path} has changed since encoding")
    if "decisions.ndjson" in index["sha256"] and (
            digest(folder / "decisions.ndjson") != index["sha256"]["decisions.ndjson"]):
        raise ValueError("Decision log changed")
    data = witness(events)
    records = rows(folder)
    comparisons = {}
    if "decisions.ndjson" in index["sha256"] and not index["updates"]:
        checked(folder, comparisons)
    timeline = moves(folder, comparisons or None)
    if (len(timeline) != sum(index["confirmed"].get(k, 0) for k in ("plant", "fire", "shovel"))
            or any(x["ack"] > run["stats"]["elapsedMs"] for x in timeline)):
        raise ValueError("Inconsistent action timeline")
    if data != json.loads((folder / "checkpoints.json").read_text()):
        raise ValueError("Mismatched checkpoint record")
    if (len(flags) != len(index["videoFlagMs"]) or index["waves"] != index["highest"]*10
            or len(records) != index["highest"]):
        raise ValueError("Unexpected checkpoint count")

    src = folder / name
    dest = VIDEOS / name
    VIDEOS.mkdir(exist_ok=True)
    if dest.exists():
        if digest(dest) != index["sha256"][name]:
            raise FileExistsError("A different recording already uses this name")
    else:
        with tempfile.TemporaryDirectory(dir=VIDEOS) as work:
            temp = Path(work) / name
            copy_film(src, temp)
            if digest(temp) != index["sha256"][name]:
                raise ValueError("Copy mismatch")
            os.link(temp, dest)
    data["film"] = {
        "name": name, "bytes": dest.stat().st_size, "sha256": index["sha256"][name],
        "engine": run["engine"], "policy": run["policy"], "updates": index["updates"],
        "formation": run.get("formation","classic"), "aimModel": run.get("aimModel","classic"),
        "heldAfterClick": index.get("heldAfterClick",0),
        "decks": index["decks"], "waves": index["waves"], "issued": index["issued"],
        "confirmed": index["confirmed"], "timingTree": index["timingTree"], **run["stats"],
    }
    data["details"] = records
    data["moves"] = timeline
    INDEX.parent.mkdir(exist_ok=True)
    INDEX.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False)+"\n")
    with INDEX.with_name("wasm-flags.csv").open("w", newline="", encoding="utf-8") as f:
        write_csv(records, f)
    print(dest)
    print(INDEX)


def local_film():
    if not INDEX.exists():
        return None
    info = json.loads(INDEX.read_text())
    name = f"roof-{info['rows'][-1]['flags']:02d}-flags-5x.mp4"
    path = VIDEOS / name
    if (info["film"]["name"] == name and path.is_file() and not path.is_symlink()
            and path.stat().st_size == info["film"]["bytes"]
            and digest(path) == info["film"]["sha256"]):
        return path
    return None


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    write_index(parser.parse_args().folder.resolve())
