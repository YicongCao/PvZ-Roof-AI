"""Verify a continuous guest recording. Add a separate progress strip and chapters."""
import argparse
import csv
import hashlib
import json
import subprocess
from collections import Counter
from itertools import pairwise
from pathlib import Path


def lines(path):
    with path.open(encoding="utf8") as stream:
        for line in stream:
            yield json.loads(line)


def probe(path):
    info = subprocess.check_output(["ffprobe", "-v", "error", "-of", "json", "-show_streams",
                                    "-show_format", "-show_chapters", path])
    return json.loads(info)


def interrupted_record(folder):
    """Read a finished raw stream left behind when a renderer stopped responding."""
    if (folder / "summary.json").exists():
        raise ValueError("An intact summary already exists")
    manifest = json.loads((folder / "run.json").read_text())
    events = list(lines(folder / "events.ndjson"))
    with (folder / "frames.csv").open() as f:
        frames = list(csv.DictReader(f))
    if not frames or not events or events[-1]["kind"] not in ("stall", "error"):
        raise ValueError("Expected an interrupted capture with a terminal error")
    last = int(frames[-1]["realMs"])
    measurements = [int(e["realMs"]) for e in frames]
    flags = [e["flags"] for e in events if e["kind"] == "flag"]
    actual = probe(folder / "capture.mkv")
    streams = [s for s in actual["streams"] if s["codec_type"] == "video"]
    if len(streams) != 1 or abs(float(actual["format"]["duration"])-len(frames)/30) > 0.05:
        raise ValueError("Stream does not match frame log")
    raw, = streams
    stats = dict(fps=30, speed=5, frames=len(frames), duration=len(frames)/30, elapsedMs=last,
                 interrupted=True, maxGap=max(b-a for a,b in pairwise([0, *measurements])),
                 repeated=sum(int(e["duplicate"]) for e in frames),
                 clip=dict(width=raw["width"], height=raw["height"]))
    return {**manifest, "stats": stats, "result": "interrupted", "highest": max(flags),
            "clicks": sum(1 for _ in lines(folder/"inputs.ndjson"))}


def check_event_times(folder, events):
    for a, b in pairwise(events):
        if a["ms"] <= b["ms"]:
            continue
        # Older recorders timestamped a progress message on emission,
        # whereas commands kept the time of the shared observation. Check
        # both original streams. Never adjust capture or flag times.
        if (a["kind"] == "opening" and b["kind"] == "act" and b["seq"] == 0
                and a["ms"] == b["ms"]+1 and a.get("t") == b["t"]):
            obs = next(lines(folder/"observations.ndjson"))
            first = next(lines(folder/"inputs.ndjson"))
            if (all(obs[k] == first[k] == b[k] for k in ("ms","t","seq","round","wave","sun"))
                    and first["action"] == b["action"] and not obs["round"] and not obs["wave"]):
                continue
        if (a["kind"] == "wave" and b["kind"] == "act" and a["ms"] == b["ms"]+1
                and a.get("t") is not None and a["t"] == b["t"]):
            obs = next((o for o in lines(folder/"observations.ndjson") if o["seq"] == b["seq"]), None)
            req = next((r for r in lines(folder/"inputs.ndjson") if r["seq"] == b["seq"]), None)
            if (obs and req and b == dict(kind="act", **req)
                    and all(obs[k] == req[k] for k in ("ms", "seq", "t", "round", "wave", "sun"))
                    and all(obs[k] == a[k] for k in ("t", "round", "wave", "sun", "flags"))):
                continue
        raise ValueError("Non-monotone event times")


def verify(folder, partial=False):
    run = interrupted_record(folder) if partial else json.loads((folder / "summary.json").read_text())
    stats = run["stats"]
    events = list(lines(folder / "events.ndjson"))
    flags = [e for e in events if e["kind"] == "flag"]
    if not flags or [e["flags"] for e in flags] != list(range(run["highest"] + 1)):
        raise ValueError("All successive completed flag counts are required")
    if (run["mode"] != 15 or events[0]["mode"] != 15 or events[0]["round"] != 0
            or events[0]["flags"] != 0 or events[0]["kind"] != "entered"
            or sum(e["kind"] == "entered" for e in events) != 1):
        raise ValueError("Expected a fresh roof game")
    check_event_times(folder, events)
    if any(a["ms"] >= b["ms"] for a, b in pairwise(flags)):
        raise ValueError("Non-monotone flag times")
    for e in flags:
        n = e["flags"]
        if n and n % 2 == 1 and (e["wave"] < 11 or e["round"] != n // 2):
            raise ValueError("Unfinished odd flag")
        if n and n % 2 == 0 and (e["round"], e["wave"]) not in [(n // 2 - 1, 20), (n // 2, 0)]:
            raise ValueError("Unfinished even flag")
    openings = [e for e in events if e["kind"] == "opening"]
    if len(openings) != 1:
        raise ValueError("Expected a single opening")
    opening, = openings
    if (opening["sun"], opening["pots"], opening["mowers"]) != (50, 15, 5):
        raise ValueError("Unexpected starting position")
    order = []
    for e in events:
        if e["kind"] == "wave":
            order.append((e["round"], e["wave"]))
    expected = [(r, w) for r in range(run["highest"] // 2) for w in range(21)]
    if order[:len(expected)] != expected or not order or order[0] != (0, 0):
        raise ValueError("Missing or repeated wave in a completed round")
    for (r, w), following in pairwise(order):
        if following != ((r, w+1) if w < 20 else (r+1, 0)):
            raise ValueError("Unexpected wave or reset")
    choices = [e for e in events if e["kind"] == "choose"]
    if ([e["round"] for e in choices] != list(range(len(choices))) or
            len(choices) < (run["highest"]+1)//2 or
            any(len(e["deck"]) != 10 or len(set(e["deck"])) != 10 for e in choices)):
        raise ValueError("Invalid deck history")
    if run["result"] == "goal" and (any(e["kind"] in ("error", "exit") for e in events)
                                    or len(choices) != (run["highest"]+1)//2):
        raise ValueError("Unexpected termination or round count")
    if stats["speed"] != 5 or stats["fps"] != 30 or flags[-1]["ms"] >= stats["elapsedMs"]:
        raise ValueError("Recording does not cover all checkpoints")
    if abs(stats["frames"] / 30 - stats["elapsedMs"] / 5000) > 0.08:
        raise ValueError("Capture timestamps do not match 5x playback")
    previous, repeated, total, gap = 0, 0, 0, 0
    with (folder / "frames.csv").open() as f:
        for frame in csv.DictReader(f):
            t = int(frame["realMs"])
            if t < previous or int(frame["frame"]) != total:
                raise ValueError("Capture timeline is not sequential")
            if frame["duplicate"] not in {"0", "1"} or (frame["duplicate"] == "1" and t != previous):
                raise ValueError("Invalid duplicate timestamp")
            gap = max(gap, t-previous)
            previous = t
            total += 1
            repeated += int(frame["duplicate"])
    if (total != stats["frames"] or repeated != stats["repeated"] or gap != stats["maxGap"]
            or previous > stats["elapsedMs"] or abs(total/30-stats["duration"]) > 0.001):
        raise ValueError("Capture frame count mismatch")
    if run["result"] == "goal" and (run["highest"] != run["target"] or stats.get("interrupted")):
        raise ValueError("Score below requested goal")
    return run, events, flags


def witness(events):
    """A compact, importable copy of the Hub's own game progress."""
    rows = []
    for e in events:
        if e["kind"] not in {"wave", "flag"}:
            continue
        row = dict(stage=e["round"], wave=e["wave"], flags=e["flags"])
        if rows and all(rows[-1][k] == row[k] for k in row):
            continue
        rows.append({"ms": e["ms"], **row})
    return dict(format="garden-roof-checkpoints", version=1, mode=15, source="guest", rows=rows)


def digest(file):
    h = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def confirmed_action(event, receipt):
    # Before v1.4, the live controller could misinterpret a picked card as a
    # cooldown. Apply the stricter rule to original logs without editing them.
    return bool(receipt and receipt["ok"] and event["sent"] and
                (event["action"]["kind"] != "plant" or receipt.get("cursor", 0) == 0))


def audit(folder, run, events, flags, output):
    """Count observed receipts separately from issued commands and model proposals."""
    receipts = {e["seq"]: e for e in lines(folder / "receipts.ndjson")}
    sent, accepted = Counter(), Counter()
    prior = -1
    actions, confirmed, held = 0, 0, 0
    for e in lines(folder / "inputs.ndjson"):
        seq, action = e["seq"], e["action"]
        if seq <= prior:
            raise ValueError("Out of order action")
        prior = seq
        receipt = receipts.pop(seq, None)
        ok = confirmed_action(e, receipt)
        if action["kind"] == "plant" and receipt and receipt.get("cursor", 0) != 0:
            held += 1
        sent[action["kind"]] += 1
        if ok:
            accepted[action["kind"]] += 1
        if action.get("why") == "timing tree":
            actions += 1
            confirmed += int(ok)
    if receipts or sum(sent.values()) != run["clicks"]:
        raise ValueError("Inconsistent command count")
    decisions = folder / "decisions.ndjson"
    proposals = sum(1 for _ in lines(decisions)) if decisions.exists() else None
    checkpoints = folder / "checkpoints.json"
    checkpoints.write_text(json.dumps(witness(events), separators=(",", ":"))+"\n")
    proof = [checkpoints, output, *(folder / p for p in [
        "events.ndjson", "frames.csv", "inputs.ndjson", "receipts.ndjson", "observations.ndjson",
        "summary.json" if (folder / "summary.json").exists() else "run.json", "capture.mkv"])]
    if decisions.exists():
        proof.append(decisions)
    report = {
        **run,
        "updates": [e for e in events if e["kind"] == "dev-version"],
        "decks": sum(e["kind"] == "choose" for e in events),
        "waves": sum(e["kind"] == "wave" and e["wave"] > 0 for e in events),
        "wallFlagMs": [e["ms"] for e in flags],
        "videoFlagMs": [round(e["ms"]/5) for e in flags],
        "issued": sent, "confirmed": accepted, "heldAfterClick": held,
        "timingTree": {"proposals": proposals, "actions": actions, "confirmed": confirmed},
        "sha256": {f.name: digest(f) for f in proof},
    }
    (folder / "verification.json").write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n")
    return report


def stamp(t):
    cs = round(t * 100)
    return f"{cs//360000}:{cs//6000%60:02d}:{cs//100%60:02d}.{cs%100:02d}"


def metadata(folder, run, events, flags):
    stats = run["stats"]
    duration = stats["frames"] / stats["fps"]
    w, h = stats["clip"]["width"], stats["clip"]["height"]
    pad = 60 if w >= 1200 else 48
    font = 27 if w >= 1200 else 22
    suffix = {"goal": "", "interrupted": " · 中断", "lost": " · 失守"}.get(run["result"], " · 未完成")
    title = f"屋顶无尽 · {run['highest']} 旗 · 5 倍速{suffix}"
    meta = [";FFMETADATA1", "title=" + title, "comment=Garden Hub WASM / AI / silent / 5x"]
    for i, e in enumerate(flags):
        start = round(e["ms"] / 5) if i else 0
        end = round(flags[i + 1]["ms"] / 5) if i + 1 < len(flags) else round(duration * 1000)
        meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={start}", f"END={end}",
                 f"title=已完成 {e['flags']} 旗" if i else "title=开局选卡"]
    (folder / "chapters.ffmeta").write_text("\n".join(meta) + "\n")
    labels = [f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h + pad}
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Main,PingFang SC,{font},&H00F7FAFB,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,4,0,0,0,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"""]
    def caption(begin, end, x, label, color):
        if round(begin*100) >= round(end*100):
            return
        pos = rf"{{\pos({round(w*x)},{h+pad//2})\1c&H{color}&}}"
        labels.append(f"Dialogue: 0,{stamp(begin)},{stamp(end)},Main,,0,0,0,,{pos}{label}")

    caption(0, duration, .022, "Garden Hub    屋顶无尽", "F1F6F6")
    caption(0, duration, .847, (suffix[3:]+"局    5×") if suffix else "策略 AI    5×", "8FD1FF")
    white = "ECEFF0"
    steps = [(0, 0, 0, 0)]
    for e in events:
        if e["kind"] in ["flag", "wave"]:
            steps.append((e["ms"]/5000, e["round"], e["wave"], e["flags"]))
    for i, (t, r, wave, n) in enumerate(steps):
        end = steps[i+1][0] if i + 1 < len(steps) else duration
        label = "选卡 / 准备" if wave == 0 else f"第 {wave} 波"
        caption(t, end, .307, f"第 {r+1} 轮    {label}", white)
        caption(t, end, .585, f"已完成  {n}  旗", "C2E977")
    (folder / "score.ass").write_text("\n".join(labels)+"\n")
    return w, h + pad


def render(folder, check=False, partial=False):
    folder = folder.resolve()
    run, events, flags = verify(folder, partial)
    stats = run["stats"]
    print(f"{run['highest']} flags, {stats['frames']} frames, {stats['elapsedMs']/1000:g}s to "
          f"{stats['duration']:.2f}s at 5x, {stats['repeated']} repeated frames", flush=True)
    if check:
        return
    w, h = metadata(folder, run, events, flags)
    prefix = {"goal":"", "interrupted":"interrupted-", "lost":"lost-"}.get(run["result"],"incomplete-")
    output = folder / f"{prefix}roof-{run['highest']:02d}-flags-5x.mp4"
    tmp = output.with_suffix(".part.mp4")
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", "capture.mkv",
                    "-i", "chapters.ffmeta", "-map", "0:v:0", "-map_metadata", "1", "-map_chapters", "1",
                    "-an", "-vf", f"pad={w}:{h}:0:0:color=0x122830,ass=score.ass", "-threads", "5",
                    "-c:v", "libx264", "-crf", "18", "-preset", "fast", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", "-g", "90", tmp.name], cwd=folder, check=True)
    info = probe(tmp)
    videos = [s for s in info["streams"] if s["codec_type"] == "video"]
    if (len(videos) != 1 or videos[0]["codec_name"] != "h264" or
        (videos[0]["width"], videos[0]["height"]) != (w, h) or
        videos[0]["avg_frame_rate"] != "30/1" or
        any(abs(float(ch["start_time"]) - (flag["ms"]/5000 if i else 0)) > 0.002
            for i, (ch, flag) in enumerate(zip(info["chapters"], flags))) or
        len(info["chapters"]) != len(flags) or int(videos[0]["nb_frames"]) != stats["frames"] or
        any(s["codec_type"] == "audio" for s in info["streams"]) or
        abs(float(videos[0]["duration"]) - stats["duration"]) > 0.04):
        raise ValueError("Encoded video did not pass verification")
    tmp.replace(output)
    report = audit(folder, run, events, flags, output)
    print(f"{output} · {w}x{h}, {len(flags)} chapters, {output.stat().st_size/1e6:.2f} MB")
    print("sha256", report["sha256"][output.name], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--check", action="store_true")
    p.add_argument("--partial", action="store_true", help="inspect an interrupted MKV without a run summary")
    args = p.parse_args()
    render(args.folder, args.check, args.partial)
