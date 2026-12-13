"""Cross-repository SDK pin agreement. Pure comparison core + a bounded fetcher limited to raw.githubusercontent.com at exact commits.

A repository's pin is where it names the SDK commit (a 40-hex SHA). The audit says whether every consumer pins the expected commit;
anything unreadable is reported as UNKNOWN, never as agreement.
"""
import json
import re
import sys
import urllib.request

SHA = re.compile(r"^[0-9a-f]{40}$")
RAW = "https://raw.githubusercontent.com/{repo}/{ref}/{path}"


def extract(text: str, pattern: str) -> list[str]:
    return re.findall(pattern, text)


def audit(manifest: dict, files: dict) -> dict:
    """manifest: {"sdk": {"repo","commit"}, "consumers": [{"repo","commit","path","pattern"}]}; files: {(repo, path): text|None}."""
    expected = manifest["sdk"]["commit"]
    if not SHA.match(expected):
        raise ValueError("expected SDK commit must be a full SHA")
    rows = []
    for c in manifest["consumers"]:
        text = files.get((c["repo"], c["path"]))
        if text is None:
            rows.append({"repo": c["repo"], "state": "UNKNOWN", "found": []})
            continue
        found = sorted(set(extract(text, c["pattern"])))
        state = "AGREE" if found == [expected] else ("MISSING" if not found else "DISAGREE")
        rows.append({"repo": c["repo"], "state": state, "found": found})
    return {"expected": expected, "rows": rows, "agreement": all(r["state"] == "AGREE" for r in rows)}


def fetch(repo: str, ref: str, path: str, limit: int = 2_000_000):
    if not SHA.match(ref) or ".." in path or not re.fullmatch(r"[A-Za-z0-9._/-]+", path) or not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", repo):
        raise ValueError("unsafe repo/ref/path")
    try:
        with urllib.request.urlopen(RAW.format(repo=repo, ref=ref, path=path), timeout=20) as r:  # noqa: S310 - fixed https host
            data = r.read(limit + 1)
    except OSError:
        return None
    return data.decode("utf-8", "replace") if len(data) <= limit else None


if __name__ == "__main__":
    manifest = json.load(open(sys.argv[1]))
    files = {(c["repo"], c["path"]): fetch(c["repo"], c["commit"], c["path"]) for c in manifest["consumers"]}
    result = audit(manifest, files)
    print(json.dumps(result, indent=1))
    sys.exit(0 if result["agreement"] else 1)
