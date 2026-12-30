import unittest
from textwrap import dedent

import pytest
import yaml

from lab_validation.validators.models.connectivity import (
    Connectivity,
    ConnectivityMatrix,
    Direction,
    Disposition,
    Flow,
)


class ConnectivityModelTest(unittest.TestCase):
    def test_deserialization(self) -> None:
        sample = dedent(
            """
entries:
  - src_hostname: h1
    src_location: h1@vrf(foo)
    disposition: success
    flow:
      dst_ip: 10.13.13.2
      application: icmp
"""
        )
        self.assertEqual(
            ConnectivityMatrix.from_dict(yaml.safe_load(sample)),
            ConnectivityMatrix(
                entries=[
                    Connectivity(
                        src_hostname="h1",
                        src_location="h1@vrf(foo)",
                        disposition=Disposition.SUCCESS,
                        flow=Flow(dst_ip="10.13.13.2", application="icmp"),
                    )
                ]
            ),
        )

    def test_deserialization_direction_and_headers(self) -> None:
        sample = dedent(
            """
entries:
  - src_hostname: asa1
    direction: forward
    disposition: failure
    flow:
      dst_ip: 10.255.2.1
      headers: {ipProtocols: [tcp], dstPorts: "179"}
"""
        )
        [entry] = ConnectivityMatrix.from_dict(yaml.safe_load(sample))
        self.assertEqual(entry.direction, Direction.FORWARD)
        self.assertEqual(
            entry.flow,
            Flow(
                dst_ip="10.255.2.1",
                headers={"ipProtocols": ["tcp"], "dstPorts": "179"},
            ),
        )


ENTRY = {"src_hostname": "h1", "disposition": "success"}
FLOW = {"dst_ip": "10.0.0.1", "application": "icmp"}


@pytest.mark.parametrize(
    "data,error,message",
    [
        ({}, ValueError, "required field"),
        ({"entries": []}, ValueError, "empty values"),
        (
            {"entries": [{**ENTRY, "flow": {**FLOW, "dst_ip": 5}}]},
            ValueError,
            "must be of string type",
        ),
        (
            {"entries": [{**ENTRY, "flow": FLOW, "direction": "reverse"}]},
            ValueError,
            "unallowed value",
        ),
        (
            {"entries": [{**ENTRY, "flow": {"dst_ip": "10.0.0.1"}}]},
            ValueError,
            "exactly one of application and headers",
        ),
        (
            {"entries": [{**ENTRY, "flow": {**FLOW, "headers": {"dstPorts": "1"}}}]},
            ValueError,
            "exactly one of application and headers",
        ),
        (
            {
                "entries": [
                    {
                        **ENTRY,
                        "flow": {
                            "dst_ip": "10.0.0.1",
                            "headers": {"srcIps": "10.0.0.2"},
                        },
                    }
                ]
            },
            ValueError,
            "unallowed value",
        ),
        (
            {
                "entries": [
                    {
                        **ENTRY,
                        "flow": {"dst_ip": "10.0.0.1", "headers": {"dstPort": "1"}},
                    }
                ]
            },
            TypeError,
            "dstPort",
        ),
    ],
)
def test_bad_file(data: dict, error: type[Exception], message: str) -> None:
    with pytest.raises(error, match=message):
        ConnectivityMatrix.from_dict(data)


if __name__ == "__main__":
    unittest.main()
