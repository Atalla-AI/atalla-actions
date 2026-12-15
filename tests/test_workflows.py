"""Structural tests for the workflows themselves: they parse, expose the declared interface, and never interpolate untrusted input into shell."""
import pathlib
import re

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows"
FILES = sorted(ROOT.glob("*.yml"))
REUSABLE = {"dependency-contract", "python-ci", "compatibility-scan", "notebook-ci", "evidence-validation", "pin-agreement", "inference-evidence-admission", "stack-graph-check"}


def load(path):
    data = yaml.safe_load(path.read_text())
    data["on"] = data.pop(True, data.get("on"))  # YAML 1.1 reads the key `on` as True
    return data


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_workflow_parses_has_permissions_and_timeouts(path):
    data = load(path)
    assert "permissions" in data and data["permissions"].get("contents") == "read"
    for name, job in data["jobs"].items():
        if "uses" not in job:
            assert "timeout-minutes" in job, f"{path.stem}/{name} has no timeout"


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_no_untrusted_expression_inside_a_shell_script(path):
    for name, job in load(path)["jobs"].items():
        for step in job.get("steps", []):
            script = step.get("run", "")
            for expr in re.findall(r"\$\{\{(.*?)\}\}", script):
                assert not re.search(r"inputs\.|github\.event|github\.head_ref|pull_request", expr), f"{path.stem}/{name}: {expr.strip()}"


def test_reusable_workflows_declare_workflow_call_and_required_inputs():
    names = {p.stem for p in FILES if "workflow_call" in (load(p)["on"] or {})}
    assert names == REUSABLE
    for stem in REUSABLE:
        inputs = load(ROOT / f"{stem}.yml")["on"]["workflow_call"].get("inputs", {})
        assert inputs, stem
        for spec in inputs.values():
            assert spec["type"] in ("string", "number", "boolean")


def test_compatibility_scan_exposes_outputs_and_scheduled_monitor_is_bounded():
    scan = load(ROOT / "compatibility-scan.yml")
    assert set(scan["on"]["workflow_call"]["outputs"]) == {"warnings", "complete"}
    monitor = load(ROOT / "monitor.yml")
    crons = [s["cron"] for s in monitor["on"]["schedule"]]
    assert len(crons) == 2 and monitor["concurrency"]["cancel-in-progress"] is False
    assert monitor["jobs"]["scan"]["with"]["sdk-ref"] and re.fullmatch(r"[0-9a-f]{40}", monitor["jobs"]["scan"]["with"]["sdk-ref"])
    issues = monitor["jobs"]["issues"]
    assert issues["permissions"]["issues"] == "write"
    others = [j for n, j in monitor["jobs"].items() if n != "issues" and "permissions" in j]
    assert all("issues" not in j["permissions"] for j in others)  # only the issues job can write


def test_write_permissions_are_confined():
    for path in FILES:
        for name, job in load(path)["jobs"].items():
            perms = job.get("permissions", {})
            writes = {k for k, v in perms.items() if v == "write"}
            assert writes <= {"issues", "security-events"}, f"{path.stem}/{name}: {writes}"


def test_dependabot_covers_actions():
    cfg = yaml.safe_load((ROOT.parent / "dependabot.yml").read_text())
    assert {u["package-ecosystem"] for u in cfg["updates"]} == {"github-actions"}
