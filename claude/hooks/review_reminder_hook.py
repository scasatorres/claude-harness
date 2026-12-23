"""SessionStart hook: remind the user that the periodic review of the harness is due.

The logic lives in installer/harness.py. Always exits 0, so it cannot break a session.
"""
import json
import sys
from pathlib import Path


def main():
    sys.dont_write_bytecode = True  # The repository must stay clean.
    repo = Path(__file__).resolve().parents[2]  # The hook is a link into the repository.
    sys.path.insert(0, str(repo / "installer"))
    import harness

    notice = harness.review_start(repo, Path.home(), json.load(sys.stdin))
    if notice:
        print(json.dumps(notice))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # A reminder is never worth an error at session start.
        pass
    sys.exit(0)
