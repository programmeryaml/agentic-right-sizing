# Clean Framework Architecture

## Design Principles

- Keep business logic pure in the domain layer.
- Keep integrations isolated in adapters.
- Keep workflows explicit and step-based.
- Keep policy in configuration, not hidden in code paths.

## Data Flow

1. Prometheus adapter returns deployment metrics history.
2. Scoring service assigns score and grade.
3. Recommendation service applies guardrails and creates proposals.
4. Kustomize adapter creates deterministic patch payloads.
5. GitHub adapter prepares PR title/body for human review.
6. Merge triggers ArgoCD sync through standard GitOps flow.

## Boundaries

- Domain layer does not import adapter code.
- Adapter layer does not decide policy.
- Workflow layer orchestrates, but does not embed scoring formulas.
- App layer handles CLI and I/O concerns only.
