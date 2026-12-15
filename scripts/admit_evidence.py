"""Admission checks for inference evidence and native-artifact records (pure functions + a small CLI).

Admissible is not validated: these checks only refuse records whose labels the record itself cannot support. Nothing here runs a model,
loads a library or contacts a service. Exit status: 0 admissible, 1 refused, 2 unreadable input.
"""
import argparse
import datetime as dt
import json
import re
import sys

SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
ENGINES = {"transformers-reference", "vllm", "mock"}
STATUSES = {"SOURCE_VALIDATED", "PACKAGED_WHEEL_VALIDATED", "VLLM_SM120_VALIDATED", "INFERENCE_NOT_RUN", "FAILED", "MOCKED"}
SCOPES = {"source-tree", "packaged-wheel", "fresh-install"}
VIAS = {"sdk-class", "direct-code", "studio-transport"}


def _utc(text):
    try:
        value = dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else None


def check_inference(doc: dict, *, now: dt.datetime, known_models: dict | None = None, max_age_days: int = 30) -> list[str]:
    """known_models: {model_id: revision}; when given, an unknown model or a different revision is refused."""
    problems = []
    if not isinstance(doc, dict):
        return ["the record must be a JSON object"]
    for field in ("evidence_zip_sha256",):
        if not SHA256.match(str(doc.get(field, ""))):
            problems.append(f"{field} must be a lowercase SHA-256")
    if not COMMIT.match(str(doc.get("revision", ""))):
        problems.append("the model revision must be a full 40-hex commit (a branch or tag name is not a pin)")
    if doc.get("engine") not in ENGINES or doc.get("status") not in STATUSES or doc.get("via") not in VIAS:
        problems.append("engine, status or via is not a recognised value")
        return problems
    when = _utc(doc.get("observed_utc"))
    if when is None:
        problems.append("observed_utc must be a timezone-aware ISO-8601 time")
    elif when > now + dt.timedelta(minutes=5):
        problems.append("observed_utc is in the future")
    elif now - when > dt.timedelta(days=max_age_days):
        problems.append(f"the evidence is stale (older than {max_age_days} days)")
    if known_models is not None:
        if doc.get("model_id") not in known_models:
            problems.append("the model is not in the known-model list")
        elif known_models[doc["model_id"]] != doc.get("revision"):
            problems.append("the model revision differs from the pinned revision")
    status, engine = doc["status"], doc["engine"]
    if (status == "MOCKED") != (engine == "mock"):
        problems.append("MOCKED and the mock engine go together")
    if engine == "mock" and doc.get("origin") != "fixture":
        problems.append("a mock record is a fixture, never observed")
    if status in ("SOURCE_VALIDATED", "PACKAGED_WHEEL_VALIDATED", "VLLM_SM120_VALIDATED"):
        if engine == "mock":
            problems.append("a mock cannot be validated")
        if doc.get("origin") != "observed":
            problems.append("a validated status needs an observed record")
        if not doc.get("checks_passed") or doc.get("checks_failed") != 0:
            problems.append("a validated status needs passed checks and zero failed checks")
        if not doc.get("gpu_name"):
            problems.append("a validated status needs the GPU that ran it (a build or import alone is not GPU evidence)")
        elif not doc.get("compute_capability"):
            problems.append("a validated status needs the GPU compute capability, not only its name (incomplete GPU identity)")
    if status == "VLLM_SM120_VALIDATED":
        if engine != "vllm":
            problems.append("a Transformers reference is never a vLLM result")
        if doc.get("via") == "direct-code":
            problems.append("VLLM_SM120_VALIDATED needs the Atalla serving path, not direct code")
        if doc.get("compute_capability") != "12.0":
            problems.append("VLLM_SM120_VALIDATED needs an SM120 (12.0) device")
    if status == "SOURCE_VALIDATED" and (doc.get("via") != "sdk-class" or not COMMIT.match(str(doc.get("sdk_source_commit", "")))):
        problems.append("SOURCE_VALIDATED needs the SDK class and the exact source commit")
    scope = doc.get("scope")
    if scope is not None and scope not in SCOPES:
        problems.append("scope must be source-tree, packaged-wheel or fresh-install")
    if scope == "packaged-wheel" and not SHA256.match(str(doc.get("wheel_sha256", ""))):
        problems.append("a packaged-wheel claim needs the sha256 of the exact wheel (a source-tree run is not packaged evidence)")
    if scope == "fresh-install" and doc.get("fresh_install") is not True:
        problems.append("a fresh-install claim needs a recorded fresh install")
    if status == "PACKAGED_WHEEL_VALIDATED" and (scope != "packaged-wheel" or doc.get("via") != "sdk-class"):
        problems.append("PACKAGED_WHEEL_VALIDATED needs scope packaged-wheel, the exact wheel sha256 and the SDK class")
    if status == "SOURCE_VALIDATED" and scope in ("packaged-wheel", "fresh-install"):
        problems.append("SOURCE_VALIDATED describes a source tree; do not attach a packaged or fresh-install scope to it")
    if doc.get("independence") == "fresh" and doc.get("fresh_install") is not True:
        problems.append("an incremental or same-session run cannot be labelled fresh without a recorded fresh install")
    return problems


def check_native(doc: dict) -> list[str]:
    """A native-artifact record. EXPERIMENTAL is always admissible; VALIDATED needs every release gate recorded as passed."""
    problems = []
    if not isinstance(doc, dict):
        return ["the record must be a JSON object"]
    if not SHA256.match(str(doc.get("sha256", ""))):
        problems.append("sha256 must be a lowercase SHA-256 of the exact library bytes")
    if not COMMIT.match(str(doc.get("source_commit", ""))):
        problems.append("source_commit must be a full 40-hex commit")
    status = doc.get("status")
    if status not in ("EXPERIMENTAL", "VALIDATED"):
        return problems + ["status must be EXPERIMENTAL or VALIDATED"]
    if status == "VALIDATED":
        gates = doc.get("gates") or {}
        builds = gates.get("independent_builds") or []
        hosts = {b.get("host_class") for b in builds if isinstance(b, dict) and b.get("sha256") == doc.get("sha256")}
        if len(hosts) < 2:
            problems.append("VALIDATED needs two independent builds with identical bytes from distinct host classes")
        for gate in ("gpu_roundtrip", "portability", "license_review", "sbom", "hash_readback"):
            if gates.get(gate) is not True:
                problems.append(f"VALIDATED needs the {gate} gate recorded as passed")
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="kind", required=True)
    inf = sub.add_parser("inference")
    inf.add_argument("record")
    inf.add_argument("--known-models", help="JSON {model_id: revision}")
    inf.add_argument("--max-age-days", type=int, default=30)
    nat = sub.add_parser("native")
    nat.add_argument("record")
    args = parser.parse_args(argv)
    try:
        doc = json.load(open(args.record))
        known = json.load(open(args.known_models)) if getattr(args, "known_models", None) else None
    except (OSError, ValueError) as error:
        print(f"unreadable input: {error}", file=sys.stderr)
        return 2
    problems = (check_inference(doc, now=dt.datetime.now(dt.timezone.utc), known_models=known, max_age_days=args.max_age_days)
                if args.kind == "inference" else check_native(doc))
    for problem in problems:
        print("REFUSED:", problem)
    print("admissible" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
