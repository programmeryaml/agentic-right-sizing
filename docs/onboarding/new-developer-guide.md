# New Developer Guide

## First Day Checklist

1. Read architecture at `docs/architecture/clean-framework.md`.
2. Run `python3 -m pip install -e '.[dev]'`.
3. Run `pytest`.
4. Run `python3 -m src.app.cli --dry-run`.

## Where To Add Code

- New scoring formula: `src/domain/scoring_service.py`
- New safety rules: `src/domain/policy_engine.py`
- New external integration: `src/adapters/`
- Workflow sequencing changes: `src/workflows/right_sizing_workflow.py`

## Readability Rules

- Prefer small pure functions over large classes.
- Keep function arguments explicit and typed.
- Add short comments only for non-obvious logic.
- One module should have one primary reason to change.
