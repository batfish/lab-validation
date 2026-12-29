import json
import os
import subprocess
from pathlib import Path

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
