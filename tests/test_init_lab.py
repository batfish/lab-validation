import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from lab_tests import lab_getters, test_labs


def test_init_lab_uploads_checkpoint_management(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lab = tmp_path / "mylab"
    (lab / "show").mkdir(parents=True)
    (lab / "show" / "host_nos.txt").write_text("{}")
    package = lab / "checkpoint_management" / "server" / "domain" / "package"
    package.mkdir(parents=True)
    (package / "show-package.json").write_text("[]")
    monkeypatch.setattr(lab_getters, "SNAPSHOT_PATH", tmp_path)
    bf = MagicMock()

    test_labs.init_lab(bf, "mylab", {})

    with zipfile.ZipFile(bf.init_snapshot.call_args.args[0]) as uploaded:
        assert (
            "mylab/checkpoint_management/server/domain/package/show-package.json"
            in uploaded.namelist()
        )
