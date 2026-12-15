"""Check a recorded stack graph (atalla.stack-graph/1). Pure standard library: reads one or two JSON files, executes nothing, installs nothing.

Exit status: 0 acceptable, 1 refused, 2 unreadable input. A graph is refused when:
  - the schema is not atalla.stack-graph/1 or the record does not label itself as recorded evidence;
  - an environment has no provenance, or a RESOLVED environment is described as installed;
  - any requirement is violated or missing inside its own environment (conflicts), unless it is listed in ``--allow`` (exact "env|requirer|requirement|spec");
  - any cross-environment difference is not classified INTENTIONAL_ISOLATION with a reason;
  - any requirement could not be evaluated (UNKNOWN edges);
  - with ``--previous``: a package of the protected ``baseline`` environment changed version or disappeared (a protected baseline is never mutated).
"""
import argparse
import json
import re
import sys

SCHEMA = "atalla.stack-graph/1"
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def baseline_versions(graph: dict) -> dict:
    return {n["name"]: n["version"] for n in graph.get("nodes", []) if n.get("env") == "baseline" and n.get("kind") not in ("model", "notebook", "pipeline", "dataset", "native")}


def check(graph: dict, *, previous: dict | None = None, allow: frozenset = frozenset()) -> list[str]:
    problems = []
    if not isinstance(graph, dict) or graph.get("schema") != SCHEMA:
        return [f"schema is not {SCHEMA}"]
    if "RECORDED EVIDENCE" not in str(graph.get("label", "")):
        problems.append("the record does not label itself RECORDED EVIDENCE")
    if not HEX64.match(str(graph.get("fingerprint", ""))):
        problems.append("fingerprint is not a lowercase SHA-256")
    provenance = graph.get("provenance") or {}
    for env in (graph.get("environments") or {}):
        text = str(provenance.get(env, ""))
        if not text.startswith(("MEASURED", "RESOLVED")):
            problems.append(f"environment {env} has no MEASURED/RESOLVED provenance")
        if text.startswith("RESOLVED") and "not an installed state" not in text:
            problems.append(f"environment {env} is RESOLVED but does not say it is not an installed state")
    for c in graph.get("conflicts") or []:
        key = f"{c.get('env')}|{c.get('from', '').split('#')[0]}|{c.get('requires')}|{c.get('spec')}"
        if key not in allow:
            problems.append(f"conflict: {key} ({c.get('state')}, found {c.get('have')})")
    for d in graph.get("differences") or []:
        if d.get("classification") != "INTENTIONAL_ISOLATION" or not d.get("reason"):
            problems.append(f"difference {d.get('name')} is not an intentional, reasoned isolation")
    unknown = (graph.get("summary") or {}).get("unknown_edges", 0)
    if unknown:
        problems.append(f"{unknown} requirement(s) could not be evaluated")
    if previous is not None:
        old, new = baseline_versions(previous), baseline_versions(graph)
        for name in sorted(old):
            if name not in new:
                problems.append(f"protected baseline package removed: {name}")
            elif new[name] != old[name]:
                problems.append(f"protected baseline package changed: {name} {old[name]} -> {new[name]}")
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("graph")
    ap.add_argument("--previous")
    ap.add_argument("--allow", action="append", default=[], help="env|requirer|requirement|spec of a conflict that is accepted and documented")
    args = ap.parse_args(argv)
    try:
        graph = json.loads(open(args.graph).read())
        previous = json.loads(open(args.previous).read()) if args.previous else None
    except (OSError, ValueError) as error:
        print(f"unreadable input: {type(error).__name__}")
        return 2
    problems = check(graph, previous=previous, allow=frozenset(args.allow))
    for p in problems:
        print("REFUSED:", p)
    if not problems:
        print("ACCEPTED: no violated requirement, no unintended difference, no unknown edge" + (", baseline unchanged" if previous else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
