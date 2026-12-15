import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import lint_workflows  # noqa: E402
import pin_agreement  # noqa: E402
import validate_notebooks as vn  # noqa: E402

CLEAN = "# %% [markdown]\n# hi\n# %%\nimport sys\nprint(sys.version)\n"


def test_clean_paste_script_passes():
    assert vn.check_source(CLEAN, paste=True) == []


@pytest.mark.parametrize("snippet, needle", [
    ("import venv\n", "virtual environment"), ("run('uv venv x')\n", "uv/conda"), ("run('pip install --target /x numpy')\n", "--target"),
    ("os.environ['LD_LIBRARY_PATH']='/x'\n", "loader path"), ("sys.path.insert(0, '/x')\n", "sys.path"),
    ("subprocess.run([py, '-I', '-S', 'x'])\n", "-S"), ("run('pip install --force-reinstall x')\n", "unsafe pip flag"),
    ("run('pip install --extra-index-url http://x y')\n", "unsafe pip flag"), ("os.system('sudo rm x')\n", "global system"),
    ("def main():\n    pass\n", "main function"), ("if __name__ == '__main__':\n    pass\n", "main guard"),
    ("app.run()\n", "app.run"),
])
def test_forbidden_patterns_are_found(snippet, needle):
    assert any(needle in p for p in vn.check_source(CLEAN + snippet, paste=True)), snippet


def test_docstring_prose_may_mention_what_the_code_refuses_but_code_may_not():
    doc = 'def f():\n    """Never use --target or venv here."""\n    return 1\n'
    assert vn.check_source(CLEAN + doc, paste=True) == []
    assert any("--target" in p for p in vn.check_source(CLEAN + 'run("pip install --target /x numpy")\n', paste=True))
    assert any("virtual environment" in p for p in vn.check_source(CLEAN + 'import venv\n', paste=True))


def test_native_apps_must_be_import_only():
    assert any("main guard" in p or "app.run" in p for p in vn.check_source(NATIVE + 'if __name__ == "__main__":\n    app.run()\n', paste=False))


def test_comments_may_mention_forbidden_things_and_syntax_errors_fail():
    assert vn.check_source(CLEAN + "# never use --target or venv here\n", paste=True) == []
    assert "syntax error" in vn.check_source("def (:\n", paste=True)[0]
    assert any("no '# %%'" in p for p in vn.check_source("x = 1\n", paste=True))


NATIVE = 'import marimo\napp = marimo.App()\n\n@app.cell\ndef _():\n    return\n'


def test_native_marimo_rules():
    assert vn.check_source(NATIVE, paste=False) == []
    assert any("app.run" in p or "main guard" in p for p in vn.check_source(NATIVE + "\napp.run()\n", paste=False))
    assert any("not a marimo app" in p for p in vn.check_source("x = 1\n", paste=False))


def test_tree_check_respects_exemptions(tmp_path):
    (tmp_path / "10-a.py").write_text(CLEAN)
    (tmp_path / "00-historical.py").write_text(CLEAN + "import venv\n")
    assert vn.check_tree(str(tmp_path), exempt=("00-historical.py",)) == []
    assert vn.check_tree(str(tmp_path))


SDK = "a" * 40
MANIFEST = {"sdk": {"repo": "o/sdk", "commit": SDK}, "consumers": [
    {"repo": "o/nb", "commit": "b" * 40, "path": "pins.json", "pattern": r'"sdk_commit":\s*"([0-9a-f]{40})"'},
    {"repo": "o/fb", "commit": "c" * 40, "path": "req.txt", "pattern": r"@([0-9a-f]{40})"}]}


def test_pin_agreement_states():
    files = {("o/nb", "pins.json"): json.dumps({"sdk_commit": SDK}), ("o/fb", "req.txt"): f"atalla-ai @ git+https://x@{SDK}"}
    assert pin_agreement.audit(MANIFEST, files)["agreement"]
    files[("o/fb", "req.txt")] = "atalla-ai @ git+https://x@" + "d" * 40
    result = pin_agreement.audit(MANIFEST, files)
    assert not result["agreement"] and result["rows"][1]["state"] == "DISAGREE"
    files[("o/fb", "req.txt")] = "nothing pinned"
    assert pin_agreement.audit(MANIFEST, files)["rows"][1]["state"] == "MISSING"
    files[("o/fb", "req.txt")] = None
    result = pin_agreement.audit(MANIFEST, files)
    assert result["rows"][1]["state"] == "UNKNOWN" and not result["agreement"]  # unreadable is never agreement
    with pytest.raises(ValueError):
        pin_agreement.audit({**MANIFEST, "sdk": {"repo": "o/sdk", "commit": "main"}}, files)


@pytest.mark.parametrize("repo, ref, path", [("o/r", "main", "a"), ("o/r", SDK, "../x"), ("o r", SDK, "a"), ("o/r", SDK, "a b")])
def test_fetch_refuses_unsafe_inputs_before_any_request(repo, ref, path):
    with pytest.raises(ValueError):
        pin_agreement.fetch(repo, ref, path)


def test_workflow_lint_catches_unpinned_and_missing_permissions(tmp_path):
    wf = tmp_path / "w.yml"
    wf.write_text("name: x\non: push\njobs:\n  a:\n    steps:\n      - uses: actions/checkout@v4\n")
    problems = lint_workflows.lint(str(tmp_path))
    assert any("unpinned" in p for p in problems) and any("permissions" in p for p in problems)
    wf.write_text("name: x\non:\n  pull_request_target:\npermissions:\n  contents: read\n")
    assert any("pull_request_target" in p for p in lint_workflows.lint(str(tmp_path)))


def test_every_workflow_in_this_repository_passes_its_own_lint():
    assert lint_workflows.lint(str(pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows")) == []


def test_no_bytecode_or_caches_are_tracked():
    import subprocess
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    tracked = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True, check=True).stdout.split()
    assert [t for t in tracked if "__pycache__" in t or t.endswith((".pyc", ".pyo"))] == []
    assert "__pycache__/" in (root / ".gitignore").read_text()


# ---- evidence admission ---------------------------------------------------------------------------------------
import datetime as _dt  # noqa: E402
import admit_evidence as admit  # noqa: E402

NOW = _dt.datetime(2026, 12, 15, 6, 0, tzinfo=_dt.timezone.utc)
REV = "7ae557604adf67be50417f59c2c2f167def9a775"


def good(**extra):
    return {"evidence_zip_sha256": "6" * 64, "model_id": "Qwen/Qwen2.5-0.5B-Instruct", "revision": REV, "engine": "transformers-reference",
            "via": "sdk-class", "status": "SOURCE_VALIDATED", "checks_passed": 25, "checks_failed": 0, "gpu_name": "RTX PRO 6000",
            "compute_capability": "12.0", "sdk_source_commit": "f" * 40, "independence": "same-session",
            "observed_utc": "2026-12-15T05:00:00+00:00", "origin": "observed"} | extra


def refused(doc, needle, **kw):
    problems = admit.check_inference(doc, now=NOW, **kw)
    assert any(needle in p for p in problems), problems


def test_a_supported_record_is_admissible():
    assert admit.check_inference(good(), now=NOW, known_models={"Qwen/Qwen2.5-0.5B-Instruct": REV}) == []


@pytest.mark.parametrize("extra, needle", [
    ({"status": "VLLM_SM120_VALIDATED"}, "never a vLLM result"),
    ({"status": "VLLM_SM120_VALIDATED", "engine": "vllm", "via": "direct-code"}, "serving path"),
    ({"status": "VLLM_SM120_VALIDATED", "engine": "vllm", "via": "studio-transport", "compute_capability": "8.6"}, "SM120"),
    ({"checks_failed": 1}, "zero failed"), ({"checks_passed": 0}, "zero failed"), ({"gpu_name": None}, "GPU that ran it"),
    ({"origin": "fixture"}, "observed record"), ({"via": "direct-code"}, "SDK class"), ({"sdk_source_commit": None}, "SDK class"),
    ({"engine": "mock"}, "MOCKED"), ({"status": "MOCKED"}, "MOCKED"), ({"revision": "main"}, "40-hex"),
    ({"independence": "fresh"}, "fresh install"), ({"observed_utc": "2026-10-01T00:00:00+00:00"}, "stale"),
    ({"observed_utc": "2027-01-01T00:00:00+00:00"}, "future"), ({"observed_utc": "2026-12-15T05:00:00"}, "timezone"),
    ({"evidence_zip_sha256": "ABC"}, "SHA-256"), ({"engine": "other"}, "recognised"),
    ({"compute_capability": None}, "incomplete GPU identity"), ({"compute_capability": ""}, "incomplete GPU identity"),
    ({"status": "BUILD_ONLY"}, "recognised"), ({"status": "COMPILED"}, "recognised"),
    ({"scope": "packaged-wheel"}, "exact wheel"), ({"scope": "packaged-wheel", "wheel_sha256": "xyz"}, "exact wheel"),
    ({"scope": "fresh-install"}, "recorded fresh install"), ({"scope": "somewhere"}, "scope must be"),
    ({"scope": "packaged-wheel", "wheel_sha256": "a" * 64}, "describes a source tree"),
])
def test_unsupported_claims_are_refused(extra, needle):
    refused(good(**extra), needle)


def test_unknown_model_and_changed_revision_are_refused():
    refused(good(), "not in the known-model list", known_models={"x/y": REV})
    refused(good(), "pinned revision", known_models={"Qwen/Qwen2.5-0.5B-Instruct": "0" * 40})


def test_mock_fixture_is_admissible_only_as_a_labelled_mock():
    mock = good(engine="mock", status="MOCKED", origin="fixture", gpu_name=None, compute_capability=None)
    assert admit.check_inference(mock, now=NOW) == []


def test_native_experimental_is_admissible_validated_needs_every_gate():
    base = {"sha256": "9" * 64, "source_commit": "a" * 40, "status": "EXPERIMENTAL"}
    assert admit.check_native(base) == []
    claim = base | {"status": "VALIDATED"}
    assert len(admit.check_native(claim)) >= 6
    gates = {k: True for k in ("gpu_roundtrip", "portability", "license_review", "sbom", "hash_readback")}
    builds = [{"host_class": "molab", "sha256": "9" * 64}, {"host_class": "github-hosted", "sha256": "9" * 64}]
    assert admit.check_native(claim | {"gates": gates | {"independent_builds": builds}}) == []
    same_host = [{"host_class": "molab", "sha256": "9" * 64}, {"host_class": "molab", "sha256": "9" * 64}]
    assert any("independent builds" in p for p in admit.check_native(claim | {"gates": gates | {"independent_builds": same_host}}))
    differing = [{"host_class": "molab", "sha256": "9" * 64}, {"host_class": "github-hosted", "sha256": "8" * 64}]
    assert any("independent builds" in p for p in admit.check_native(claim | {"gates": gates | {"independent_builds": differing}}))


def test_cli_exit_codes(tmp_path):
    path = tmp_path / "r.json"
    path.write_text(json.dumps(good(observed_utc=_dt.datetime.now(_dt.timezone.utc).isoformat())))
    assert admit.main(["inference", str(path)]) == 0
    path.write_text(json.dumps(good(engine="mock")))
    assert admit.main(["inference", str(path)]) == 1
    assert admit.main(["inference", str(tmp_path / "missing.json")]) == 2


def test_packaged_wheel_evidence_has_its_own_label():
    wheel = good(scope="packaged-wheel", wheel_sha256="c" * 64, status="PACKAGED_WHEEL_VALIDATED")
    assert admit.check_inference(wheel, now=NOW) == []
    refused(good(status="PACKAGED_WHEEL_VALIDATED"), "needs scope packaged-wheel")
    refused(wheel | {"via": "direct-code"}, "needs scope packaged-wheel")
    refused(wheel | {"wheel_sha256": None}, "exact wheel")
    refused(good(scope="packaged-wheel", wheel_sha256="c" * 64), "describes a source tree")   # the source label must not be reused
    assert admit.check_inference(good(scope="source-tree"), now=NOW) == []
