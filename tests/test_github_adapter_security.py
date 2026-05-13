from pathlib import Path

import pytest

from src.adapters.github_adapter import GitHubAdapter


def test_normalize_repo_handles_https_and_ssh_formats() -> None:
    adapter = GitHubAdapter()

    assert (
        adapter._normalize_repo("https://github.com/programmeryaml/agentic-right-sizing.git")
        == "github.com/programmeryaml/agentic-right-sizing"
    )
    assert (
        adapter._normalize_repo("git@github.com:programmeryaml/agentic-right-sizing.git")
        == "github.com/programmeryaml/agentic-right-sizing"
    )


def test_ensure_origin_allowed_rejects_empty_allowlist(tmp_path: Path) -> None:
    adapter = GitHubAdapter()
    with pytest.raises(ValueError):
        adapter.ensure_origin_allowed(tmp_path, [])


def test_ensure_origin_allowed_rejects_non_allowed_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = GitHubAdapter()

    class Result:
        def __init__(self, stdout: str) -> None:
            self.stdout = stdout

    monkeypatch.setattr(
        adapter,
        "_run_git",
        lambda _repo_path, _args: Result("https://github.com/other/repo.git\n"),
    )

    with pytest.raises(PermissionError):
        adapter.ensure_origin_allowed(
            Path("."),
            ["https://github.com/programmeryaml/agentic-right-sizing.git"],
        )


def test_ensure_origin_allowed_accepts_matching_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = GitHubAdapter()

    class Result:
        def __init__(self, stdout: str) -> None:
            self.stdout = stdout

    monkeypatch.setattr(
        adapter,
        "_run_git",
        lambda _repo_path, _args: Result(
            "git@github.com:programmeryaml/agentic-right-sizing.git\n"
        ),
    )

    adapter.ensure_origin_allowed(
        Path("."),
        ["https://github.com/programmeryaml/agentic-right-sizing.git"],
    )
