"""Tests for the Junos route_next_hops check.

Fixtures are real `show route table inet.0 <prefix> exact | display json`
output from vJunos-router 25.4R1.12 while building the
junos_bgp_med_best_path lab.
"""

from __future__ import annotations

import pytest

from lab_builder import validate
from lab_builder.config import VJUNOS_ROUTER
from lab_builder.models import NodeInfo

# 192.0.2.64/26: the active path is via 10.0.12.1 with MED 10; a second path
# via 10.0.14.1 has MED 100.
ROUTE_TWO_PATHS = """\
{
    "route-information": [
        {
            "attributes": {
                "xmlns": "http://xml.juniper.net/junos/25.4R0/junos-routing"
            },
            "route-table": [
                {
                    "table-name": [
                        {
                            "data": "inet.0"
                        }
                    ],
                    "destination-count": [
                        {
                            "data": "9"
                        }
                    ],
                    "total-route-count": [
                        {
                            "data": "12"
                        }
                    ],
                    "active-route-count": [
                        {
                            "data": "9"
                        }
                    ],
                    "holddown-route-count": [
                        {
                            "data": "0"
                        }
                    ],
                    "hidden-route-count": [
                        {
                            "data": "0"
                        }
                    ],
                    "rt": [
                        {
                            "attributes": {
                                "junos:style": "brief"
                            },
                            "rt-destination": [
                                {
                                    "data": "192.0.2.64/26"
                                }
                            ],
                            "rt-entry": [
                                {
                                    "active-tag": [
                                        {
                                            "data": "*"
                                        }
                                    ],
                                    "current-active": [
                                        {
                                            "data": [
                                                null
                                            ]
                                        }
                                    ],
                                    "last-active": [
                                        {
                                            "data": [
                                                null
                                            ]
                                        }
                                    ],
                                    "protocol-name": [
                                        {
                                            "data": "BGP"
                                        }
                                    ],
                                    "preference": [
                                        {
                                            "data": "170"
                                        }
                                    ],
                                    "age": [
                                        {
                                            "data": "00:06:42",
                                            "attributes": {
                                                "junos:seconds": "402"
                                            }
                                        }
                                    ],
                                    "med": [
                                        {
                                            "data": "10"
                                        }
                                    ],
                                    "local-preference": [
                                        {
                                            "data": "100"
                                        }
                                    ],
                                    "as-path": [
                                        {
                                            "data": "64496 I"
                                        }
                                    ],
                                    "validation-state": [
                                        {
                                            "data": "unverified"
                                        }
                                    ],
                                    "nh": [
                                        {
                                            "selected-next-hop": [
                                                {
                                                    "data": [
                                                        null
                                                    ]
                                                }
                                            ],
                                            "to": [
                                                {
                                                    "data": "10.0.12.1"
                                                }
                                            ],
                                            "via": [
                                                {
                                                    "data": "ge-0/0/0.0"
                                                }
                                            ]
                                        }
                                    ]
                                },
                                {
                                    "active-tag": [
                                        {}
                                    ],
                                    "protocol-name": [
                                        {
                                            "data": "BGP"
                                        }
                                    ],
                                    "preference": [
                                        {
                                            "data": "170"
                                        }
                                    ],
                                    "age": [
                                        {
                                            "data": "00:06:40",
                                            "attributes": {
                                                "junos:seconds": "400"
                                            }
                                        }
                                    ],
                                    "med": [
                                        {
                                            "data": "100"
                                        }
                                    ],
                                    "local-preference": [
                                        {
                                            "data": "100"
                                        }
                                    ],
                                    "as-path": [
                                        {
                                            "data": "64496 I"
                                        }
                                    ],
                                    "validation-state": [
                                        {
                                            "data": "unverified"
                                        }
                                    ],
                                    "nh": [
                                        {
                                            "selected-next-hop": [
                                                {
                                                    "data": [
                                                        null
                                                    ]
                                                }
                                            ],
                                            "to": [
                                                {
                                                    "data": "10.0.14.1"
                                                }
                                            ],
                                            "via": [
                                                {
                                                    "data": "ge-0/0/2.0"
                                                }
                                            ]
                                        }
                                    ]
                                }
                            ]
                        }
                    ]
                }
            ]
        }
    ]
}
"""

# 192.0.2.1/32: no such route.
ROUTE_ABSENT = """\
{
    "route-information": [
        {
            "attributes": {
                "xmlns": "http://xml.juniper.net/junos/25.4R0/junos-routing"
            }
        }
    ]
}
"""


@pytest.fixture()
def junos_node() -> NodeInfo:
    return NodeInfo(
        name="r1",
        kind="juniper_vjunosrouter",
        profile=VJUNOS_ROUTER,
        management_ip="1.2.3.4",
    )


def _patch_run_command(monkeypatch, output: str) -> None:
    monkeypatch.setattr(validate, "run_command", lambda *a, **k: output)


class TestJunosRouteNextHops:
    def test_match(self, monkeypatch, junos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, ROUTE_TWO_PATHS)
        result = validate.check_route_next_hops(
            junos_node, "inet.0", "192.0.2.64/26", ["10.0.12.1"], 10
        )
        assert result.passed, result.detail
        assert result.detail == "192.0.2.64/26: via ['10.0.12.1'], metric 10"

    def test_inactive_path_next_hop(self, monkeypatch, junos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, ROUTE_TWO_PATHS)
        result = validate.check_route_next_hops(
            junos_node, "inet.0", "192.0.2.64/26", ["10.0.14.1"], None
        )
        assert not result.passed

    def test_wrong_metric(self, monkeypatch, junos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, ROUTE_TWO_PATHS)
        result = validate.check_route_next_hops(
            junos_node, "inet.0", "192.0.2.64/26", ["10.0.12.1"], 100
        )
        assert not result.passed

    def test_absent(self, monkeypatch, junos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, ROUTE_ABSENT)
        result = validate.check_route_next_hops(
            junos_node, "inet.0", "192.0.2.1/32", ["10.0.12.1"], None
        )
        assert not result.passed
        assert result.detail == "192.0.2.1/32: no active route"
