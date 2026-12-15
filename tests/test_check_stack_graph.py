import copy
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import check_stack_graph as c  # noqa: E402

GOOD = {
    "schema": c.SCHEMA, "label": "RECORDED EVIDENCE, not a live state", "fingerprint": "a" * 64,
    "environments": {"baseline": {}, "rapids-isolated": {}},
    "provenance": {"baseline": "MEASURED on molab", "rapids-isolated": "RESOLVED by pip --dry-run; not an installed state"},
    "conflicts": [], "differences": [{"name": "numba", "classification": "INTENTIONAL_ISOLATION", "reason": "RAPIDS caps numba"}],
    "summary": {"unknown_edges": 0},
    "nodes": [{"env": "baseline", "kind": "python-dist", "name": "numba", "version": "0.68.0"}, {"env": "baseline", "kind": "model", "name": "m", "version": "r"}],
}


def test_good_graph_is_accepted():
    assert c.check(GOOD) == []


def test_wrong_schema_or_unlabelled_record_is_refused():
    assert c.check({**GOOD, "schema": "x"}) == [f"schema is not {c.SCHEMA}"]
    assert any("RECORDED EVIDENCE" in p for p in c.check({**GOOD, "label": "live"}))


def test_conflict_is_refused_unless_explicitly_allowed():
    g = {**GOOD, "conflicts": [{"env": "baseline", "from": "vllm#1", "requires": "numba", "spec": "<0.65", "state": "VIOLATED", "have": "0.68.0"}]}
    assert any(p.startswith("conflict:") for p in c.check(g))
    assert c.check(g, allow=frozenset({"baseline|vllm|numba|<0.65"})) == []


def test_unintended_difference_and_unknown_edges_are_refused():
    g = copy.deepcopy(GOOD); g["differences"][0]["classification"] = "UNINTENDED"
    assert any("not an intentional" in p for p in c.check(g))
    g = {**copy.deepcopy(GOOD), "summary": {"unknown_edges": 2}}
    assert any("could not be evaluated" in p for p in c.check(g))


def test_resolved_environment_may_not_pass_as_installed():
    g = copy.deepcopy(GOOD); g["provenance"]["rapids-isolated"] = "RESOLVED by pip"
    assert any("does not say it is not an installed state" in p for p in c.check(g))


def test_protected_baseline_change_or_removal_is_refused():
    changed = copy.deepcopy(GOOD); changed["nodes"][0]["version"] = "0.65.0"
    assert c.check(changed, previous=GOOD) == ["protected baseline package changed: numba 0.68.0 -> 0.65.0"]
    removed = copy.deepcopy(GOOD); removed["nodes"] = removed["nodes"][1:]
    assert c.check(removed, previous=GOOD) == ["protected baseline package removed: numba"]


def test_cli_exit_codes(tmp_path, capsys):
    ok = tmp_path / "g.json"; ok.write_text(json.dumps(GOOD))
    assert c.main([str(ok)]) == 0
    bad = tmp_path / "b.json"; bad.write_text(json.dumps({**GOOD, "summary": {"unknown_edges": 1}}))
    assert c.main([str(bad)]) == 1
    assert c.main([str(tmp_path / "missing.json")]) == 2
