"""Pin and verify local sources. Never initialize the upstream game-data bundles."""
import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
HUB = ROOT / "pvz-garden-hub"
ENGINE = ROOT / "PvZ-Emulator"
HUB_REV = "0fff2b71bc482d18ea952a61b3661a03a76f5b7d"
ENGINE_REV = "198b2155c88a92e7dc057180e2876f167b23aab9"
HUB_CODE = re.compile(
    r"(?:\.gitignore|\.dockerignore|\.github/workflows/[^/]+\.yml|README(?:\.zh-CN)?\.md|"
    r"UI_KIT\.md|VALIDACAO\.md|docs/[^/]+\.md|engine/garden\.inc|licenses/[^/]+\.txt|"
    r"scripts/.*\.(?:py|sh)|server/.*\.(?:ts|json|gitignore)|tests/.*\.py|"
    r"tools/.*\.(?:sh|py|txt)|web/(?:src/.*\.(?:js|ts|vue|css)|[^/]+\.(?:ts|json|html|gitignore))|"
    r"Dockerfile|docker-compose\.yml)"
)


def git(path: Path, *args: str, data=None):
    return subprocess.run(["git", *args], cwd=path, text=True, input=data,
                          check=True, stdout=subprocess.PIPE).stdout.strip()


def ensure(path: Path, repo: str, rev: str, sparse=False):
    if not path.exists():
        url = "https://github.com/" + repo + ".git"
        with tempfile.TemporaryDirectory(prefix=".clone-", dir=BUILD) as folder:
            temp = Path(folder)
            if sparse:
                trace = subprocess.run(
                    ["git", "-c", "protocol.version=2", "ls-remote", url, "HEAD"],
                    env={**os.environ, "GIT_TRACE_PACKET": "1"}, text=True,
                    capture_output=True, check=True).stderr
                if not any("fetch=" in l and "filter" in l for l in trace.splitlines()):
                    raise RuntimeError("Garden Hub requires a Git server supporting blob filtering")
            git(temp, "init", "-q")
            git(temp, "remote", "add", "origin", url)
            if sparse:
                git(temp, "config", "remote.origin.promisor", "true")
                git(temp, "config", "remote.origin.partialclonefilter", "blob:none")
            git(temp, "fetch", "--no-tags", "--depth=1",
                *(["--filter=blob:none"] if sparse else []), "origin", rev)
            if sparse:
                names = git(temp, "ls-tree", "--name-only", "-r", rev).splitlines()
                selected = ["/" + name for name in names if HUB_CODE.fullmatch(name)]
                git(temp, "sparse-checkout", "set", "--no-cone", "--stdin",
                    data="\n".join(selected) + "\n")
            git(temp, "checkout", "--detach", rev)
            temp.rename(path)
    if git(path, "rev-parse", "HEAD") != rev:
        raise RuntimeError(f"{path.name} is not at {rev}. Existing checkout left intact.")
    if git(path, "status", "--porcelain", "--untracked-files=normal"):
        raise RuntimeError(f"{path.name} contains local changes. Preserve those changes before building.")
    print(f"{path.name}  {rev[:12]}", flush=True)


def sync():
    BUILD.mkdir(exist_ok=True)
    ensure(HUB, "TakeshiKaneshivo/pvz-garden-hub", HUB_REV, sparse=True)
    ensure(ENGINE, "FinBird/PvZ-Emulator", ENGINE_REV)


if __name__ == "__main__":
    sync()
