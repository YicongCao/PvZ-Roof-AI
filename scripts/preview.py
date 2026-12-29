"""Bundle the local viewer with a compact 5× copy that opens without a server."""
import json
from pathlib import Path
import subprocess
import tempfile

from footage import probe
from frontend import ENTRY
from showcase import INDEX, local_film


def validate(path, film, chapters):
    info = probe(path)
    video, = [s for s in info["streams"] if s["codec_type"] == "video"]
    if (int(video["nb_frames"]) != film["frames"] or video["avg_frame_rate"] != "30/1"
            or video["codec_name"] != "h264" or video["width"] != 896
            or any(s["codec_type"] == "audio" for s in info["streams"])
            or abs(float(video["duration"])-film["duration"]) > .04
            or len(info["chapters"]) != len(chapters)
            or any(abs(float(out["start_time"])-float(src["start_time"])) > .002
                   or out["tags"]["title"] != src["tags"]["title"]
                   for src, out in zip(chapters, info["chapters"]))
            or path.stat().st_size > 512 * 1024**2):
        raise ValueError("Preview differs from the indexed film or exceeds the bundle limit")


def bundle():
    original = local_film()
    if not original:
        raise ValueError("Original recording did not match the chapter index")
    record = json.loads(INDEX.read_text())
    film = record["film"]
    page = ENTRY.read_text()
    root = '<html lang="zh-CN">'
    if page.count(root) != 1 or film["sha256"] not in page or film["speed"] != 5:
        raise ValueError("Rebuild the viewer for this recording first")
    chapters = probe(original)["chapters"]
    if len(chapters) != len(record["details"])+1:
        raise ValueError("Incomplete chapter list")
    # Reserve room for container overhead and the encoder's two-second buffer.
    peak = min(2800, int(475 * 1024**2 * 8 / 1000 / film["duration"]))
    folder = ENTRY.parent/"local"
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as work:
        movie = Path(work)/"match.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", original, "-map", "0:v:0",
                        "-map_chapters", "0", "-an", "-vf", "scale=896:-2:flags=lanczos,setsar=1",
                        "-c:v", "libx264", "-threads", "5", "-preset", "fast", "-crf", "23",
                        "-maxrate", f"{peak}k", "-bufsize", f"{peak*2}k", "-g", "60",
                        "-pix_fmt", "yuv420p", "-movflags", "+faststart", movie], check=True)
        validate(movie, film, chapters)
        html = Path(work)/"index.html"
        html.write_text(page.replace(root, '<html lang="zh-CN" data-film="preview">'))
        print(f"5× preview verified, {len(chapters)} chapters, {movie.stat().st_size/1e6:.1f} MB")
        movie.replace(folder/movie.name)
        html.replace(folder/html.name)
    print(folder/"index.html")


if __name__ == "__main__":
    bundle()
