"""SubagentStart hook: give an agent the lessons learned from its past failures.

The logic lives in installer/harness.py. Always exits 0, so it cannot stop an agent.
"""
import json
import sys
from pathlib import Path


def main():
    sys.dont_write_bytecode = True  # The repository must stay clean.
    repo = Path(__file__).resolve().parents[2]  # The hook is a link into the repository.
    sys.path.insert(0, str(repo / "installer"))
    import harness

    output = harness.subagent_start(repo, Path.home(), json.load(sys.stdin))
    if output:
        print(json.dumps(output))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # A lesson is never worth an error at agent launch.
        pass
    sys.exit(0)
