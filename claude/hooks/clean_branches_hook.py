"""SessionStart hook: clean merged branches of the session's repository in the background.

Prints nothing and always exits 0, so it can neither delay nor break a session.
"""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

INTERVAL = 300  # Seconds between automatic runs in the same repository.
SCRIPT = Path(__file__).resolve().parent.parent / "skills" / "git" / "clean_branches.py"


def start():
    cwd = json.load(sys.stdin)["cwd"]
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")}
    found = subprocess.run(["git", "-C", cwd, "rev-parse", "--git-common-dir"], env=env,
                           capture_output=True, text=True, timeout=3)
    if found.returncode:
        return
    common = os.path.realpath(os.path.join(cwd, found.stdout.rstrip("\n")))
    stamps = Path.home() / ".config" / "claude-harness" / "cleanup"
    stamp = stamps / hashlib.sha256(os.fsencode(common)).hexdigest()
    if stamp.exists() and 0 <= time.time() - stamp.stat().st_mtime < INTERVAL:
        return
    stamps.mkdir(parents=True, exist_ok=True)
    stamp.touch()
    subprocess.Popen([sys.executable, "-I", str(SCRIPT), "--repo", cwd, "--quiet"], cwd=cwd, env=env,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


if __name__ == "__main__":
    try:
        start()
    except Exception:  # A cleanup is never worth an error at session start.
        pass
    sys.exit(0)
