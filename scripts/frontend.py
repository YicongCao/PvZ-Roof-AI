"""Overlay the replay page in a disposable copy of Garden Hub's real Vue web project."""
import base64
import gzip
import hashlib
import json
import re
import shutil
import subprocess

from dependencies import BUILD, HUB, HUB_CODE, ROOT
from native import build
from policy import demo
from replay import capture, encode

WEB = BUILD / "hub/web"
OUT = ROOT / "dist"
ENTRY = OUT / "roof-replay.html"


def checked_replace(file, needle, replacement, count=1):
    src = file.read_text()
    if src.count(needle) != count:
        raise RuntimeError(f"Review integration with upstream. Unexpected marker in {file.name}")
    file.write_text(src.replace(needle, replacement))


def prepare():
    WEB.mkdir(parents=True, exist_ok=True)
    # web/src here is entirely a build product. Do not edit the user's checkout.
    if (WEB / "src").exists():
        shutil.rmtree(WEB / "src")
    for file in (HUB / "web").rglob("*"):
        relative = file.relative_to(HUB)
        if file.is_file() and "node_modules" not in relative.parts and HUB_CODE.fullmatch(str(relative)):
            dest = WEB / file.relative_to(HUB / "web")
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)
    overlay = WEB / "src/replay"
    shutil.copytree(ROOT / "playground", overlay, ignore=shutil.ignore_patterns("*.html", "generated.ts"))
    shutil.copyfile(ROOT / "playground/replay.html", WEB / "replay.html")
    # Code-only checkout: use the analytics mark instead of the game's icon.
    (WEB / "public").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "playground/mark.svg", WEB / "public/roof-mark.svg")
    for f in ["sandbox.html", "index.html", "play.html", "src/player/PlayerApp.vue",
              "src/sandbox/SandboxApp.vue", "src/lib/page-meta.ts"]:
        path = WEB / f
        text = path.read_text().replace("/sunflower-icon.png", "/roof-mark.svg")
        text = text.replace("image/png", "image/svg+xml") if f.endswith(".html") else text
        path.write_text(text.replace('<link rel="manifest" href="/manifest.webmanifest" />', ""))
    checked_replace(WEB / "vite.config.ts", "input: {",
                    "input: {\n        replay: resolve(__dirname, 'replay.html'),")
    lobby = WEB / "src/lobby/LobbyApp.vue"
    sandbox = '<a href="/sandbox.html" class="sandbox-discreet-link">'
    checked_replace(lobby, sandbox,
                    '<a href="/replay.html" class="sandbox-discreet-link">策略回放</a>\n            '+sandbox, 2)
    player = WEB / "src/player/PlayerApp.vue"
    checked_replace(player, '<script setup lang="ts">',
                    '<script setup lang="ts">\nimport HubRecorder from "../replay/HubRecorder.vue";')
    checked_replace(player, '<div class="toolbar-right">', '<div class="toolbar-right">\n'
                    '        <HubRecorder v-if="isGuest && engineReady" :bridge="engineModule" />')
    # Build an additional one-file entry without any lobby, media or service worker.
    (WEB / "vite.replay.ts").write_text("""
import {defineConfig} from 'vite'
import vue from '@vitejs/plugin-vue'
export default defineConfig({
  plugins:[vue()], base:'./', publicDir:false,
  build:{
    outDir:'static-build', emptyOutDir:true, modulePreload:false, cssCodeSplit:false,
    rollupOptions:{input:'replay.html',output:{
      inlineDynamicImports:true,entryFileNames:'replay.js',assetFileNames:'[name][extname]'
    }}
  }
})
""")


def demos():
    entries = []
    for source, name, seed in [
        ("examples/paired.json", "投放时机", 1),
        (None, "决策树", 417),
        ("examples/multistep.json", "动作被拒", 2),
        ("benchmarks/selected-plan.json", "独立测试", 97),
        ("examples/paired.json", "第二组对照", 32),
    ]:
        if source:
            plan = json.loads((ROOT / source).read_text())
            plan["seed"] = seed
            raw = encode(capture(plan))
        else:
            raw = encode(demo(seed))
        blob = base64.b64encode(gzip.compress(raw, compresslevel=7, mtime=0)).decode("ascii")
        entries.append(dict(seed=seed, name=name, data=blob))
    experiment = json.loads((ROOT / "benchmarks/experiment.json").read_text())
    tree = json.loads((ROOT / "benchmarks/policy-results.json").read_text())
    wasm = json.loads((ROOT / "benchmarks/wasm.json").read_text())
    (WEB / "src/replay/generated.ts").write_text(
        "export const demos=" + json.dumps(entries, ensure_ascii=False, separators=(",", ":")) +
        "\nexport const experiment=" + json.dumps(experiment) +
        "\nexport const tree=" + json.dumps(tree) +
        "\nexport const wasm=" + json.dumps(wasm, separators=(",", ":")) + "\n")


def install():
    lock = hashlib.sha256((WEB / "package-lock.json").read_bytes()).hexdigest()
    stamp = WEB / "node_modules/.roof-stamp"
    if not stamp.exists() or stamp.read_text() != lock:
        subprocess.run(["npm", "ci", "--ignore-scripts", "--cache", BUILD / "npm-cache",
                        "--no-audit", "--no-fund"], cwd=WEB, check=True)
        stamp.write_text(lock)


def export_html():
    dist = WEB / "static-build"
    doc = (dist / "replay.html").read_text()
    js = (dist / "replay.js").read_text().replace("</script", "<\\/script")
    css, = dist.glob("*.css")
    doc, n = re.subn(r'<script [^>]*src="[^"]*replay\.js"[^>]*></script>', '', doc)
    assert n == 1
    doc, n = re.subn(r'<link [^>]*href="[^"]*\.css"[^>]*>', lambda _: "<style>"+css.read_text()+"</style>", doc)
    assert n == 1 and '<script src=' not in doc and 'modulepreload' not in doc
    doc = doc.replace("</body>", "<script>"+js+"</script></body>")
    OUT.mkdir(exist_ok=True)
    ENTRY.write_text(doc)
    print(f"Standalone: {ENTRY} ({ENTRY.stat().st_size:,} bytes)")


def frontend():
    build()
    prepare()
    demos()
    install()
    subprocess.run(["npm", "run", "build"], cwd=WEB, check=True)
    subprocess.run([WEB / "node_modules/.bin/vite", "build", "--config", "vite.replay.ts"],
                   cwd=WEB, check=True)
    export_html()


if __name__ == "__main__":
    frontend()
