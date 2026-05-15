# Agentic Right-Sizing

Readable, policy-driven right-sizing for Kubernetes deployments.

## Goals

- Evaluate stateless deployments using historical metrics.
- Assign a deployment grade (A-F) and score (0-100).
- Generate bounded recommendations for resources and replicas.
- Open pull requests for engineer review before ArgoCD applies changes.

## Architecture

The codebase follows a layered structure:

- `src/domain`: pure business logic and models.
- `src/adapters`: integrations (Prometheus, GitHub, Kustomize files).
- `src/workflows`: orchestration stages.
- `src/app`: CLI entrypoint.

## Product Requirements Document

- Current-system C-level PRD: `docs/prd/current-system-prd.md`

## Grading Score Transparency

The scoring formula stays policy-safe and deterministic. Each deployment score uses:

- Base score starts at 100.
- Waste penalty when P95/request is below 0.5 for CPU or memory.
- Saturation penalty when P95/request is above 1.0 for CPU or memory.
- Variance penalty from CPU and memory usage variance.
- Final score formula: `score = clamp(round(100 - total_penalty), 0, 100)`.
- Grade thresholds: `A>=90, B>=80, C>=70, D>=60, F<60`.

You can inspect score breakdown in:

- CLI run output (`python3 -m src.app.cli --dry-run`)
- PR body under each deployment in `Score Breakdown`
- Dashboard HTML/JSON (`artifacts/dashboard/latest.html` and `artifacts/dashboard/latest.json`)

## Quickstart

1. Install dependencies:

```bash
python3 -m pip install -e '.[dev]'
```

2. Dry-run with fixtures:

```bash
python3 -m src.app.cli --dry-run
```

2a. Dry-run with KRR-compatible strategy mode:

```bash
python3 -m src.app.cli --dry-run --strategy krr-simple
```

3. Run against a real cluster (OrbStack Kubernetes):

```bash
python3 -m src.app.cli --real-cluster --prom-url http://localhost:9090 --dry-run
```

4. Write Kustomize patches and open PR:

```bash
python3 -m src.app.cli --write-patches --open-pr --allowed-repo https://github.com/your-org/your-repo.git --reviewer platform-owner
```

5. Run tests:

```bash
pytest
```

6. View generated dashboard artifacts after any run:

```bash
open artifacts/dashboard/latest.html
```

## OrbStack Test Notes

1. Ensure kubectl context points to OrbStack:

```bash
kubectl config current-context
```

2. Bootstrap local test environment (sample app + Prometheus stack):

```bash
./scripts/orbstack_bootstrap.sh
```

3. Run full real test flow (load generation + dry-run + patch generation):

```bash
./scripts/run_real_test.sh
```

This command uses `config/policy.orbstack.yaml` to exclude monitoring workloads
from recommendations during local testing.

4. Open PR from the real test run (requires git remote + gh auth):

```bash
OPEN_PR=1 ALLOWED_REPO=https://github.com/programmeryaml/agentic-right-sizing.git REVIEWER=dummy ./scripts/run_real_test.sh
```

5. Tear down test environment:

```bash
./scripts/orbstack_teardown.sh
```

6. If needed, manual port-forward to Prometheus:

```bash
PROM_SVC=$(kubectl -n rs-test-monitoring get svc \
	-l app.kubernetes.io/instance=rs-kube-prom,app=kube-prometheus-stack-prometheus \
	-o jsonpath='{.items[0].metadata.name}')
kubectl -n rs-test-monitoring port-forward "svc/$PROM_SVC" 9090:9090
```

## Prometheus Queries

The real-cluster mode discovers deployments and resources from kubectl, then
queries Prometheus by namespace and deployment pod prefix. If Prometheus query
fails for a deployment, the adapter keeps sizing conservative by using current
request values and low confidence.

## Dashboard Output

The CLI now generates a local dashboard for each run:

- Latest HTML: `artifacts/dashboard/latest.html`
- Latest JSON: `artifacts/dashboard/latest.json`
- History HTML: `artifacts/dashboard/run-<timestamp>.html`
- History JSON: `artifacts/dashboard/run-<timestamp>.json`

You can change output location with `--dashboard-dir`.

## Security Guardrail: GitHub Repo Allowlist

PR operations are denied unless the local `origin` remote matches an explicit
allowlist.

- CLI option: `--allowed-repo` (can be repeated)
- Environment option: `RS_ALLOWED_REPOS` (comma-separated)

Examples:

```bash
python3 -m src.app.cli \
	--write-patches \
	--open-pr \
	--allowed-repo https://github.com/programmeryaml/agentic-right-sizing.git \
	--reviewer dummy
```

```bash
RS_ALLOWED_REPOS=https://github.com/programmeryaml/agentic-right-sizing.git \
python3 -m src.app.cli --write-patches --open-pr --reviewer dummy
```
