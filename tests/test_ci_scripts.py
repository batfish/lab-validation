import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / ".github" / "scripts"


def _shard(labs: list[str], count: int) -> list[dict]:
    result = subprocess.run(
        ["bash", str(SCRIPTS / "shard-labs"), str(count)],
        input="".join(f"{lab}\n" for lab in labs),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_shard_labs_assigns_every_lab_once() -> None:
    labs = [f"lab{i}" for i in range(23)]
    shards = _shard(labs, 10)

    assert [s["index"] for s in shards] == list(range(10))
    assigned = [lab for s in shards for lab in s["labs"].split()]
    assert sorted(assigned) == sorted(labs)
    assert {len(s["labs"].split()) for s in shards} == {2, 3}


def test_shard_labs_omits_empty_shards() -> None:
    assert _shard(["a", "b"], 10) == [
        {"index": 0, "labs": "a"},
        {"index": 1, "labs": "b"},
    ]


def test_run_lab_shard_runs_every_lab_and_reports_failures(tmp_path: Path) -> None:
    # A stand-in for `python -m pytest` that fails for the lab named "bad".
    fake_python = tmp_path / "python"
    fake_python.write_text(
        '#!/usr/bin/env bash\necho "ran ${@: -1}"\n[[ "${@: -1}" != --labname=bad ]]\n'
    )
    fake_python.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}"}

    def run(*labs: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPTS / "run-lab-shard"), *labs],
            env=env,
            capture_output=True,
            text=True,
        )

    result = run("first", "bad", "last")
    assert result.returncode == 1
    assert "ran --labname=last" in result.stdout
    assert "::error::Lab bad failed" in result.stdout
    assert "::error::Lab last failed" not in result.stdout

    assert run("first", "last").returncode == 0
    assert run().returncode == 2


def _git(repo: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", *identity, *args], cwd=repo, check=True, capture_output=True)


def _write(repo: Path, path: str, content: str) -> None:
    (repo / path).parent.mkdir(parents=True, exist_ok=True)
    (repo / path).write_text(content)


def _commit(repo: Path) -> None:
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "c")


def _pr_repo(repo: Path, change: Callable[[Path], None]) -> Path:
    """A checkout of a pull request's merge commit, as actions/checkout makes it.

    Main gains a change to src/ after the pull request branches from it.
    """
    _git(repo, "init", "-q", "-b", "main")
    for path in [
        "snapshots/a/f",
        "snapshots/b/f",
        "snapshots/c/f",
        "src/x.py",
        "src/y.py",
    ]:
        _write(repo, path, f"{path}\n")
    _commit(repo)
    _git(repo, "switch", "-q", "-c", "pr")
    change(repo)
    _commit(repo)
    _git(repo, "switch", "-q", "main")
    _write(repo, "src/main_only.py", "")
    _commit(repo)
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge", "pr")
    return repo


def _select(repo: Path, event: str = "pull_request") -> list[str]:
    result = subprocess.run(
        ["bash", str(SCRIPTS / "select-labs"), event],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stderr, "the choice of labs is logged"
    return result.stdout.split()


ALL_LABS = ["a", "b", "c"]


@pytest.mark.parametrize(
    "changes,expected",
    [
        (["snapshots/a/f"], ["a"]),
        (["snapshots/a/f", "snapshots/b/new"], ["a", "b"]),
        (["snapshots/a/f", "src/x.py"], ALL_LABS),
        (["README.md"], ALL_LABS),
        ([], ALL_LABS),
    ],
)
def test_select_labs_by_changed_files(
    tmp_path: Path, changes: list[str], expected: list[str]
) -> None:
    def change(repo: Path) -> None:
        for path in changes:
            _write(repo, path, "changed\n")

    assert _select(_pr_repo(tmp_path, change)) == expected


def test_select_labs_runs_all_when_a_lab_is_only_deleted(tmp_path: Path) -> None:
    repo = _pr_repo(tmp_path, lambda repo: shutil.rmtree(repo / "snapshots/a"))
    assert _select(repo) == ["b", "c"]  # every lab that is left


def test_select_labs_counts_both_ends_of_a_move(tmp_path: Path) -> None:
    def change(repo: Path) -> None:
        (repo / "snapshots/a/f").rename(repo / "snapshots/b/moved")
        _write(repo, "snapshots/a/other", "")

    assert _select(_pr_repo(tmp_path, change)) == ["a", "b"]


def test_select_labs_runs_all_for_a_file_moved_into_a_lab(tmp_path: Path) -> None:
    def change(repo: Path) -> None:
        (repo / "src/x.py").rename(repo / "snapshots/a/x.py")

    assert _select(_pr_repo(tmp_path, change)) == ALL_LABS


def test_select_labs_runs_all_for_other_events(tmp_path: Path) -> None:
    repo = _pr_repo(tmp_path, lambda repo: _write(repo, "snapshots/a/f", "new\n"))
    assert _select(repo, "push") == ALL_LABS


def test_select_labs_runs_all_without_a_merge_commit(tmp_path: Path) -> None:
    repo = _pr_repo(tmp_path, lambda repo: _write(repo, "snapshots/a/f", "new\n"))
    _git(repo, "switch", "-q", "pr")
    assert _select(repo) == ALL_LABS
