# atalla-actions

Reusable, read-only, **CPU-only** GitHub Actions workflows for Atalla repositories. GitHub-hosted runners are CPU machines: nothing here
validates GPU hardware, installs CUDA or RAPIDS, or touches secrets.

| Workflow | Purpose |
|---|---|
| `dependency-contract.yml` | Installs the Atalla SDK at an exact commit and runs `atalla env verify` (and `atalla env plan` for a pip dry-run report). |
| `python-ci.yml` | Generic CPU pytest job for a caller project. |
| `self-test.yml` | Runs the above against fixtures and lints every workflow (full-SHA action pins, declared permissions, no `pull_request_target`). |

Callers must pin this repository by full commit SHA and pass an SDK commit SHA (not a branch name). The compatibility engine itself lives in
the SDK (`atalla.compatibility`); this repository only invokes it.

Status: the fixtures are emulated metadata used to test the workflows, not observations of a real machine.
