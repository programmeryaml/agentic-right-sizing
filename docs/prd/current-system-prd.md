# Product Requirements Document (PRD)

## Agentic Right-Sizing for Kubernetes

Date: 2026-05-13  
Status: Current-System Baseline (Implemented Scope Review)

## 1. Executive Summary

This product automates Kubernetes deployment right-sizing recommendations with a human-governed GitOps flow. It analyzes workload behavior, assigns a quality score and grade, proposes safe resource updates, and opens pull requests for review before merge and deployment.

The current system already delivers core value expected at C-level:

- Cost efficiency through controlled reduction of over-provisioned resources.
- Risk reduction through policy guardrails and confidence gating.
- Governance through pull request review, repository allowlist security, and auditable artifacts.
- Operational transparency through generated dashboards and repeatable local real-cluster validation.

## 2. Business Problem and Opportunity

Organizations often over-provision CPU/memory requests due to limited usage visibility and high change risk. This creates recurring cloud spend waste and inconsistent operational practices.

This system addresses that by standardizing right-sizing decisions based on historical metrics and enforcing controlled change management.

## 3. Product Goals

1. Evaluate deployments from historical usage and produce objective sizing health signals.
2. Generate safe, policy-compliant resource and replica recommendations.
3. Enforce human review before deployment via PR-centered GitOps workflow.
4. Increase decision transparency with run dashboards and traceable artifacts.
5. Reduce accidental or unauthorized PR operations through repository allowlist controls.

## 3A. Grading Methodology (Transparent)

The system keeps a deterministic scoring model and now exposes the component breakdown in CLI, PR body, and dashboard artifacts.

- Base score starts at 100.
- Waste penalty increases when utilization ratio (P95/request) is below 0.5.
- Saturation penalty increases when utilization ratio (P95/request) is above 1.0.
- Variance penalty increases with combined CPU and memory variance.
- Final score: `score = clamp(round(100 - total_penalty), 0, 100)`.
- Grade thresholds: `A>=90, B>=80, C>=70, D>=60, F<60`.

Transparency evidence:

- CLI per-workload score breakdown output: src/app/cli.py
- PR per-workload score breakdown block: src/adapters/github_adapter.py
- Dashboard penalty/utilization columns and JSON fields: src/reporting/dashboard.py
- Component-level scoring calculations: src/domain/scoring_service.py

## 4. Scope

### In Scope (Current System)

- Deployment scoring with grade A-F and score 0-100.
- Optional KRR-compatible mode (`krr-simple`) for formula migration comparison.
- Recommendation guardrails based on confidence and policy limits.
- Real-cluster inventory from kubectl and usage from Prometheus.
- Deterministic Kustomize patch generation.
- PR body generation and optional PR creation with reviewer assignment.
- Repo allowlist enforcement for PR operations.
- Local static dashboard generation (latest + history JSON/HTML).
- OrbStack-based real environment bootstrap and test flow scripts.

### Out of Scope (Current System)

- Built-in direct ArgoCD API orchestration from the CLI.
- Multi-cluster fleet scheduling/orchestration.
- Financial reporting integration (actual currency savings dashboard).

### Formula Migration Note

To reduce rollout risk, KRR formula alignment is implemented in additive mode:

- `legacy` mode remains default behavior.
- `krr-simple` mode applies KRR-style recommendation formula intent (cpu percentile request and memory max+buffer), with strategy mode clearly shown in CLI, PR output, and dashboard.

## 5. Stakeholders

- Executive Sponsor (CTO/VP Engineering): approve adoption and rollout stage.
- Platform Engineering: own policy and operational guardrails.
- Service Owners: review and approve workload-specific changes.
- SRE/Operations: monitor post-merge behavior and rollback readiness.

## 6. Feature Compliance Matrix (C-Level View)

Status legend: Met / Partial / Gap

| Capability | C-level expectation | Status | Evidence in repo | Acceptance criteria |
|---|---|---|---|---|
| Historical workload evaluation | System evaluates workloads from usage history | Met | src/adapters/prometheus_adapter.py, src/adapters/kubernetes_adapter.py, scripts/run_real_test.sh | For each evaluated deployment, metrics and current resources are available in workflow output |
| Grade and score output | Every evaluated deployment gets score (0-100) and grade (A-F) | Met | src/domain/scoring_service.py, tests/test_scoring_service.py | Score and grade generated for all records in run |
| Policy-bounded recommendation | Recommendations are bounded by confidence and downsize limits | Met | src/domain/recommendation_service.py, src/domain/policy_engine.py, config/policy.yaml, tests/test_recommendation_service.py | No recommendation violates max downsize or min confidence policy |
| Deterministic patch generation | Output patches are deterministic and GitOps-ready | Met | src/adapters/kustomize_adapter.py | Patch files and kustomization entries are written consistently |
| Automated PR proposal | System can open PR with generated body and reviewer assignment | Met | src/adapters/github_adapter.py, src/app/cli.py | With valid git/gh context and allowlist, PR URL is created |
| Repository restriction control | PR operations only allowed to approved repository list | Met | src/adapters/github_adapter.py, src/app/cli.py, tests/test_github_adapter_security.py | Command fails when allowlist missing/mismatch; succeeds for matching origin |
| Human review governance | Platform/service owner review enforced prior to merge | Partial | .github/pull_request_template/right-sizing.md, .github/CODEOWNERS | Platform review intent exists; org-specific reviewer enforcement still needs final org mapping |
| GitOps deployment path (ArgoCD) | Changes applied through Git merge and ArgoCD sync process | Partial | docs/architecture/clean-framework.md, README.md | GitOps expectation documented; no direct ArgoCD validation hook in code |
| Dashboard visibility | Leaders can view current cluster and PR-change summary | Met | src/reporting/dashboard.py, tests/test_dashboard_reporting.py, artifacts/dashboard/latest.html | HTML/JSON generated each run with summary + filterable records |
| Real environment validation | Team can run local real-cluster E2E validation | Met | scripts/orbstack_bootstrap.sh, scripts/run_real_test.sh, scripts/orbstack_teardown.sh | End-to-end script completes and produces patch/dashboard artifacts |

## 7. Non-Functional Requirements and Current Posture

### Security

- Repo allowlist is default-deny for PR operations.
- PR execution requires explicit allowed repository configuration.
- Remaining hardening opportunity: branch-level allowlist and stronger org policy integration.

### Reliability

- If Prometheus query fails, system uses conservative fallback values to avoid speculative downsizing.
- Workflow remains executable in fixture mode for deterministic dry-runs.

### Operability

- CLI supports dry-run, write-patches, and open-pr stages.
- Dashboard artifacts are generated locally per run for audit and comparison.

## 8. Success Metrics (KPI)

### Leading Indicators

- Recommendation confidence distribution: percent of records above min confidence.
- PR review lead time: median hours from PR open to approval.
- Policy compliance rate: percent of recommendations accepted without manual policy exceptions.

### Lagging Indicators

- Resource efficiency gain: median percent reduction in CPU/memory request over approved workloads.
- Incident regression rate: post-merge incidents attributable to right-sizing changes.
- Adoption coverage: percent of eligible deployments processed by workflow.

## 9. Risks and Mitigations

| Risk | Impact | Current mitigation | Next action |
|---|---|---|---|
| Incorrect downsizing under poor data quality | Service performance degradation | Confidence threshold + conservative Prometheus fallback | Add canary verification automation per service |
| Unauthorized PR target | Governance breach | Repo allowlist enforcement | Add branch/ref allowlist and signed-commit policy |
| Review quality inconsistency | Unsafe merges | PR template + CODEOWNERS placeholder | Replace placeholder with real org teams and required checks |
| GitOps sync visibility gap | Delayed detection after merge | Dashboard and PR traceability | Integrate ArgoCD sync/health status checks in future phase |

## 10. Rollout Recommendation

### Decision Request

Approve current system for controlled production pilot with platform-owned policy and mandatory reviewer gates.

### 30/60/90 Day Plan

- Day 30: finalize org CODEOWNERS, required checks, and service owner mapping.
- Day 60: add ArgoCD sync-status evidence loop and branch-level allowlist hardening.
- Day 90: publish savings and reliability dashboard for executive monthly review.

## 11. Sign-off Checklist

- [ ] Platform team confirms policy thresholds and exclusion rules.
- [ ] Security confirms repository allowlist policy and reviewer governance.
- [ ] Service owners confirm rollback readiness for pilot services.
- [ ] Executive sponsor approves pilot scope and KPI targets.

## 12. Evidence Appendix

- Core workflow: src/workflows/right_sizing_workflow.py
- Scoring model: src/domain/scoring_service.py
- Recommendation guardrails: src/domain/recommendation_service.py
- Policy controls: src/domain/policy_engine.py and config/policy.yaml
- PR automation and allowlist: src/adapters/github_adapter.py and src/app/cli.py
- Dashboard artifacts: src/reporting/dashboard.py and artifacts/dashboard/latest.html
- Real-environment scripts: scripts/run_real_test.sh, scripts/orbstack_bootstrap.sh
- Validation tests: tests/test_scoring_service.py, tests/test_recommendation_service.py, tests/test_workflow.py, tests/test_github_adapter_security.py, tests/test_dashboard_reporting.py