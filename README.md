# atalla-actions

Reusable, read-only, **CPU-only** GitHub Actions workflows for Atalla repositories. GitHub-hosted runners are CPU machines: nothing here
validates GPU hardware, installs CUDA or RAPIDS, or touches secrets.

| Workflow | Purpose |
|---|---|
| `dependency-contract.yml` | Installs the Atalla SDK at an exact commit and runs `atalla env verify` (and `atalla env plan` for a pip dry-run report). |
| `python-ci.yml` | Generic CPU pytest job for a caller project. |
| `compatibility-scan.yml` | Bounded, cached, conditional upstream metadata scan (PyPI, NVIDIA index, GitHub releases) and drift events. |
| `monitor.yml` | Daily critical-package and weekly full-baseline schedules; files at most 5 deduplicated issues per run (separate write-scoped job). |
| `notebook-ci.yml` | Static validation of notebook sources: no custom environments, target trees, loader paths, main guards. Never executes notebooks. |
| `evidence-validation.yml` | Admissibility check of uploaded GPU evidence against its snapshot and expected SDK commit. |
| `pin-agreement.yml` | Cross-repository SDK pin audit; unreadable is UNKNOWN, never agreement. |
| `codeql.yml`, `dependency-review.yml`, `dependabot.yml` | Supported security scanning and update PRs for this repository. |
| `self-test.yml` | Runs the above against fixtures and lints every workflow (full-SHA action pins, declared permissions, no `pull_request_target`). |

Callers must pin this repository by full commit SHA and pass an SDK commit SHA (not a branch name). The compatibility engine itself lives in
the SDK (`atalla.compatibility`); this repository only invokes it.

Status: the fixtures are emulated metadata used to test the workflows, not observations of a real machine.

## Limits (read these)
- Schedules are best effort. The scan records its own generation time and drift reports stale scans; nothing observes molab between founder snapshots.
- The baseline in `baselines/` is the founder's 2026-12-13 `pip list` (names and versions only). Metadata drift is compared to upstream, not to a live molab.
- Metadata findings never promote a GPU profile; promotion needs founder-run GPU evidence.
