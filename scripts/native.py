"""Build the read-only FinBird checkout with the host C++23 toolchain."""
import argparse
import os
import platform
import shlex
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dependencies import BUILD, ENGINE, ENGINE_REV, ROOT, sync

PROGRAM = BUILD / "roof-telemetry"


def build(objects_only=False):
    sync()
    out = BUILD / "obj" / ENGINE_REV[:12]
    out.mkdir(parents=True, exist_ok=True)
    compiler = shlex.split(os.getenv("CXX", "xcrun clang++" if platform.system() == "Darwin" else "c++"))
    # The upstream Windows build relies on the transitive headers below.
    flags = ["-std=c++23", "-O2", "-DNDEBUG", "-I.", "-Ilib", "-Isystem", "-Iobject", "-Ilearning"]
    for header in ["cstring", "cmath", "algorithm", "format"]:
        flags += ["-include", header]
    inputs = [Path("world.cpp")]
    for folder in ("object", "system", "learning"):
        inputs.extend(sorted((ENGINE / folder).rglob("*.cpp")))
    if not objects_only:
        inputs.append(ROOT / "native/trace.cpp")
    signature = subprocess.check_output([*compiler, "--version"], text=True) + str(compiler + flags)
    stamp = out / "toolchain"
    changed = not stamp.exists() or stamp.read_text() != signature
    if changed:
        for obj in out.glob("*.o"):
            obj.unlink()
        stamp.write_text(signature)

    def compile_object(source):
        local = source if not source.is_absolute() else source.relative_to(ROOT)
        obj = out / ("_".join(local.parts) + ".o")
        if not obj.exists() or obj.stat().st_mtime < (ENGINE / source).stat().st_mtime:
            tmp = obj.with_suffix(".part")
            subprocess.run([*compiler, *flags, "-c", source, "-o", tmp], cwd=ENGINE, check=True)
            tmp.replace(obj)
        return obj

    with ThreadPoolExecutor(max_workers=min(os.cpu_count() or 2, 5)) as pool:
        objects = list(pool.map(compile_object, inputs))
    if objects_only:
        return
    if not PROGRAM.exists() or any(obj.stat().st_mtime > PROGRAM.stat().st_mtime for obj in objects):
        binary = PROGRAM.with_suffix(".part")
        subprocess.run([*compiler, "-std=c++23", *objects, "-o", binary], check=True)
        binary.replace(PROGRAM)
    print(PROGRAM.relative_to(ROOT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--objects-only", action="store_true")
    build(parser.parse_args().objects_only)
