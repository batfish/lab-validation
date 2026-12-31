import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest
from pybatfish.exception import BatfishException

from lab_tests import lab_getters, test_labs
from lab_tests.bf_getters import BatfishAnswerError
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


def _run_case(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    output: SimpleNamespace | None,
) -> MagicMock:
    """Runs one case: r1's P2_OUT gives 10.1.0.0/24 MED 201 toward AS 65002.

    action and output are Batfish's. Returns the session mock.
    """
    validation = tmp_path / "mylab" / "validation"
    validation.mkdir(parents=True)
    (validation / "routing_policy_matches.json").write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "node": "r1",
                        "policy": "P2_OUT",
                        "direction": "out",
                        "route": {"network": "10.1.0.0/24", "asPath": [65001]},
                        "session": {
                            "localAs": 65000,
                            "remoteAs": 65002,
                            "localIp": "10.0.2.0",
                            "remoteIp": "10.0.2.1",
                        },
                        "action": "PERMIT",
                        "output": {"metric": 201},
                    }
                ]
            }
        )
    )
    monkeypatch.setattr(lab_getters, "SNAPSHOT_PATH", tmp_path)
    bf = MagicMock()
    bf.q.testRoutePolicies.return_value.answer.return_value.frame.return_value = (
        pd.DataFrame({"Action": [action], "Output_Route": [output]})
    )
    pytestconfig = MagicMock()
    pytestconfig.getoption.return_value = "mylab"

    test_labs.test_routing_policy_matches(bf, "snapshot", pytestconfig)
    return bf


def test_case_passes_session_and_direction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bf = _run_case(tmp_path, monkeypatch, "PERMIT", SimpleNamespace(metric=201))

    kwargs = bf.q.testRoutePolicies.call_args.kwargs
    assert kwargs["direction"] == "out"
    assert kwargs["bgpSessionProperties"].remoteAs == 65002
    assert kwargs["inputRoutes"][0].asPath == [65001]


def test_case_wrong_attribute_is_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValidationError) as e:
        _run_case(tmp_path, monkeypatch, "PERMIT", SimpleNamespace(metric=299))

    assert e.value.failures == [
        "r1 P2_OUT out 10.1.0.0/24: metric device 201, Batfish 299"
    ]


def test_case_wrong_action_is_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValidationError) as e:
        _run_case(tmp_path, monkeypatch, "DENY", None)

    assert e.value.failures == [
        "r1 P2_OUT out 10.1.0.0/24: device PERMIT, Batfish DENY"
    ]


def test_case_batfish_error_is_a_validation_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A policy Batfish fails to evaluate fails the test as a sickbay can expect."""
    case = {
        "node": "r1",
        "policy": "P",
        "direction": "in",
        "route": {"network": "10.1.0.0/24", "asPath": [65001]},
        "action": "PERMIT",
    }
    validation = tmp_path / "mylab" / "validation"
    validation.mkdir(parents=True)
    (validation / "routing_policy_matches.json").write_text(
        json.dumps({"cases": [case]})
    )
    monkeypatch.setattr(lab_getters, "SNAPSHOT_PATH", tmp_path)
    pytestconfig = MagicMock()
    pytestconfig.getoption.return_value = "mylab"
    bf = MagicMock()
    bf.q.testRoutePolicies.return_value.answer.side_effect = BatfishException(
        "java.util.regex.PatternSyntaxException: Illegal repetition"
    )

    with pytest.raises(BatfishAnswerError, match="Illegal repetition"):
        test_labs.test_routing_policy_matches(bf, "snapshot", pytestconfig)
