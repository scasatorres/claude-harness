"""UserPromptSubmit hook: warn Claude when the context of the session grows too large.

The logic lives in installer/harness.py. Always exits 0, so it cannot block a prompt.
"""
import json
import sys
from pathlib import Path


def main():
    sys.dont_write_bytecode = True  # The repository must stay clean.
    repo = Path(__file__).resolve().parents[2]  # The hook is a link into the repository.
    sys.path.insert(0, str(repo / "installer"))
    import harness

    output = harness.prompt_submit(repo, Path.home(), json.load(sys.stdin))
    if output:
        print(json.dumps(output))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # A warning is never worth an error on every prompt.
        pass
    sys.exit(0)
