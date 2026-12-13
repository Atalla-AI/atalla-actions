"""Workflow lint: full-SHA action pins, declared permissions, no pull_request_target trigger."""
import pathlib
import re
import sys

USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)", re.M)
TRIGGER = re.compile(r"^\s*pull_request_target\s*:", re.M)


def lint(root: str = ".github/workflows") -> list[str]:
    bad = []
    for f in sorted(pathlib.Path(root).glob("*.yml")):
        text = f.read_text()
        if not re.search(r"^permissions:", text, re.M):
            bad.append(f"{f}: no top-level permissions block")
        if TRIGGER.search(text):
            bad.append(f"{f}: pull_request_target trigger")
        for ref in USES.findall(text):
            if not ref.startswith("./") and not re.search(r"@[0-9a-f]{40}$", ref):
                bad.append(f"{f}: unpinned {ref}")
    return bad


if __name__ == "__main__":
    problems = lint(*sys.argv[1:])
    print("\n".join(problems) or "workflow lint ok")
    sys.exit(1 if problems else 0)
