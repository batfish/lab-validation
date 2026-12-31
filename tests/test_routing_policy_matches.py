import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest

from lab_tests import lab_getters, test_labs
from lab_validation.validators.vendor_validator import ValidationError


def _run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, actions: dict[str, str]
) -> None:
    """Runs the test for a policy P that the device uses to permit 10.0.0.0/8 only.

    actions maps each input prefix to Batfish's action.
    """
    validation = tmp_path / "mylab" / "validation"
    validation.mkdir(parents=True)
    (validation / "routing_policy_matches.json").write_text(
        json.dumps(
            {
                "node": "r1",
                "routes": list(actions),
                "policies": {"P": ["10.0.0.0/8"]},
            }
        )
    )
    monkeypatch.setattr(lab_getters, "SNAPSHOT_PATH", tmp_path)
    bf = MagicMock()
    bf.q.testRoutePolicies.return_value.answer.return_value.frame.return_value = (
        pd.DataFrame(
            {
                "Input_Route": [SimpleNamespace(network=p) for p in actions],
                "Policy_Name": ["P"] * len(actions),
                "Action": list(actions.values()),
            }
        )
    )
    pytestconfig = MagicMock()
    pytestconfig.getoption.return_value = "mylab"

    test_labs.test_routing_policy_matches(bf, "snapshot", pytestconfig)


def test_every_wrong_verdict_is_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValidationError) as e:
        _run(
            tmp_path,
            monkeypatch,
            {"10.0.0.0/8": "DENY", "192.0.2.0/24": "DENY", "198.51.100.0/24": "PERMIT"},
        )

    assert e.value.failures == [
        "P 10.0.0.0/8: device PERMIT, Batfish DENY",
        "P 198.51.100.0/24: device DENY, Batfish PERMIT",
    ]


def test_matching_verdicts_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(tmp_path, monkeypatch, {"10.0.0.0/8": "PERMIT", "192.0.2.0/24": "DENY"})
