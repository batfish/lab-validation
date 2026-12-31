"""Tests for the Junos route_next_hops check.

Fixtures are real device output: `show route table inet.0 <prefix> exact |
display json` from vJunos-router 25.4R1.12 while building the
junos_bgp_med_best_path lab, and single routes from the `show route |
display json` of merged labs.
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


# 182.42.1.1/32 from junos_ospf_area_range_override_metric (abr1): an OSPF route,
# which has a metric and no MED. Table counters and attributes removed.
ROUTE_OSPF = """\
{
    "route-information": [
        {
            "route-table": [
                {
                    "table-name": [
                        {
                            "data": "inet.0"
                        }
                    ],
                    "rt": [
                        {
                            "attributes": {
                                "junos:style": "brief"
                            },
                            "rt-destination": [
                                {
                                    "data": "182.42.1.1/32"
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
                                            "data": "OSPF"
                                        }
                                    ],
                                    "preference": [
                                        {
                                            "data": "10"
                                        }
                                    ],
                                    "age": [
                                        {
                                            "data": "00:00:34",
                                            "attributes": {
                                                "junos:seconds": "34"
                                            }
                                        }
                                    ],
                                    "metric": [
                                        {
                                            "data": "11"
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
                                                    "data": "10.11.0.1"
                                                }
                                            ],
                                            "via": [
                                                {
                                                    "data": "ge-0/0/1.0"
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

# 5.5.5.5/32 from sonic_bgp_lab (r01): the active BGP route has two next hops,
# one of them selected, and no MED or metric. Table counters and attributes removed.
ROUTE_ECMP = """\
{
    "route-information": [
        {
            "route-table": [
                {
                    "table-name": [
                        {
                            "data": "inet.0"
                        }
                    ],
                    "rt": [
                        {
                            "attributes": {
                                "junos:style": "brief"
                            },
                            "rt-destination": [
                                {
                                    "data": "5.5.5.5/32"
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
                                            "data": "01:43:48",
                                            "attributes": {
                                                "junos:seconds": "6228"
                                            }
                                        }
                                    ],
                                    "local-preference": [
                                        {
                                            "data": "100"
                                        }
                                    ],
                                    "learned-from": [
                                        {
                                            "data": "10.1.12.2"
                                        }
                                    ],
                                    "as-path": [
                                        {
                                            "data": "65040 65041 65042 I"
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
                                                    "data": "10.1.11.2"
                                                }
                                            ],
                                            "via": [
                                                {
                                                    "data": "em3.0"
                                                }
                                            ]
                                        },
                                        {
                                            "to": [
                                                {
                                                    "data": "10.1.12.2"
                                                }
                                            ],
                                            "via": [
                                                {
                                                    "data": "em5.0"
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
                                            "data": "01:43:48",
                                            "attributes": {
                                                "junos:seconds": "6228"
                                            }
                                        }
                                    ],
                                    "local-preference": [
                                        {
                                            "data": "100"
                                        }
                                    ],
                                    "as-path": [
                                        {
                                            "data": "65040 65041 65042 I"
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
                                                    "data": "10.1.11.2"
                                                }
                                            ],
                                            "via": [
                                                {
                                                    "data": "em3.0"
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

# `show route table nosuch.0 198.51.100.0/24 exact | display json`: a table that
# the device does not have.
ROUTE_UNKNOWN_TABLE = """\
{
    "route-table-error" : [
    {
        "route-table-error-str" : [
        {
            "data" : "No routing tables matching specification."
        }
        ]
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

    @pytest.mark.parametrize("metric,passed", [(11, True), (10, False)])
    def test_metric_without_med(
        self, monkeypatch, junos_node: NodeInfo, metric: int, passed: bool
    ) -> None:
        _patch_run_command(monkeypatch, ROUTE_OSPF)
        result = validate.check_route_next_hops(
            junos_node, "inet.0", "182.42.1.1/32", ["10.11.0.1"], metric
        )
        assert result.passed == passed
        assert result.detail == "182.42.1.1/32: via ['10.11.0.1'], metric 11"

    @pytest.mark.parametrize(
        "next_hops,passed",
        [(["10.1.11.2", "10.1.12.2"], True), (["10.1.11.2"], False)],
    )
    def test_all_next_hops(
        self, monkeypatch, junos_node: NodeInfo, next_hops: list[str], passed: bool
    ) -> None:
        _patch_run_command(monkeypatch, ROUTE_ECMP)
        result = validate.check_route_next_hops(
            junos_node, "inet.0", "5.5.5.5/32", next_hops, None
        )
        assert result.passed == passed
        assert result.detail == (
            "5.5.5.5/32: via ['10.1.11.2', '10.1.12.2'], metric None"
        )

    def test_unknown_table(self, monkeypatch, junos_node: NodeInfo) -> None:
        _patch_run_command(monkeypatch, ROUTE_UNKNOWN_TABLE)
        result = validate.check_route_next_hops(
            junos_node, "nosuch.0", "198.51.100.0/24", ["10.0.12.1"], None
        )
        assert not result.passed
        assert result.detail == (
            "table nosuch.0: No routing tables matching specification."
        )
