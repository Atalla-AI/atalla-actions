"""Report upstream releases that differ from the qualified versions. Reads public metadata only; installs and changes nothing."""
import json
import os
import pathlib
import sys
import urllib.request


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "atalla-actions", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def latest(component, get=fetch):
    if component["source"] == "pypi":
        return get(f"https://pypi.org/pypi/{component['id']}/json")["info"]["version"]
    releases = [r for r in get(f"https://api.github.com/repos/{component['id']}/releases?per_page=10") if not r.get("draft")]
    return max(releases, key=lambda r: r.get("published_at") or "")["tag_name"]   # the API does not list by publication time


def compare(components, get=fetch):
    rows = []
    for component in components:
        try:
            seen = str(latest(component, get))
            state = "SAME" if seen == component["qualified"] else "DIFFERENT"
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            seen, state = None, "UNAVAILABLE"   # never reported as unchanged
        rows.append({"name": component["name"], "qualified": component["qualified"], "latest": seen, "state": state})
    return rows


def main(path):
    rows = compare(json.loads(pathlib.Path(path).read_text())["components"])
    table = "| component | qualified | latest | state |\n|---|---|---|---|\n" + "".join(
        f"| {r['name']} | {r['qualified']} | {r['latest'] or '?'} | {r['state']} |\n" for r in rows)
    print(table)
    for r in rows:
        if r["state"] != "SAME":
            print(f"::warning::{r['name']}: qualified {r['qualified']}, latest {r['latest'] or 'unavailable'}")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
            out.write("## Qualified versions\n\n" + table)


if __name__ == "__main__":
    main(sys.argv[1])
