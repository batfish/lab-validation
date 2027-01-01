import json

import pytest

from lab_validation.parsers.junos.commands.bgp_routes import (
    _get_aggregator,
    _get_as_path,
    convert_active,
    parse_show_route_protocol_bgp_display_json,
    parse_show_route_protocol_bgp_evpn_communities,
)
from lab_validation.parsers.junos.models.routes import JunosBgpRoute


def test_parse_show_route_protocol_bgp_display_json() -> None:
    text = """
    {
    "route-information" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/junos/17.4R1/junos-routing"},
        "route-table" : [
        {
            "comment" : "keepalive",
            "table-name" : [
            {
                "data" : "inet.0"
            }
            ],
            "destination-count" : [
            {
                "data" : "15"
            }
            ],
            "total-route-count" : [
            {
                "data" : "16"
            }
            ],
            "active-route-count" : [
            {
                "data" : "15"
            }
            ],
            "holddown-route-count" : [
            {
                "data" : "0"
            }
            ],
            "hidden-route-count" : [
            {
                "data" : "0"
            }
            ],
            "rt" : [
            {
                "attributes" : {"junos:style" : "brief"},
                "rt-destination" : [
                {
                    "data" : "10.10.10.0/24"
                }
                ],
                "rt-entry" : [
                {
                    "active-tag" : [
                    {
                        "data" : "*"
                    }
                    ],
                    "current-active" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "last-active" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "protocol-name" : [
                    {
                        "data" : "BGP"
                    }
                    ],
                    "preference" : [
                    {
                        "data" : "170"
                    }
                    ],
                    "age" : [
                    {
                        "data" : "1d 03:16:30",
                        "attributes" : {"junos:seconds" : "98190"}
                    }
                    ],
                    "med" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "local-preference" : [
                    {
                        "data" : "100"
                    }
                    ],
                    "as-path" : [
                    {
                        "data" : "1 I"
                    }
                    ],
                    "validation-state" : [
                    {
                        "data" : "unverified"
                    }
                    ],
                    "nh" : [
                    {
                        "selected-next-hop" : [
                        {
                            "data" : [null]
                        }
                        ],
                        "to" : [
                        {
                            "data" : "10.10.50.1"
                        }
                        ],
                        "via" : [
                        {
                            "data" : "xe-0/0/0.0"
                        }
                        ]
                    }
                    ]
                }
                ]
            },
            {
                "attributes" : {"junos:style" : "brief"},
                "rt-destination" : [
                {
                    "data" : "10.10.20.0/24"
                }
                ],
                "rt-entry" : [
                {
                    "active-tag" : [
                    {
                    }
                    ],
                    "current-active" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "last-active" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "protocol-name" : [
                    {
                        "data" : "BGP"
                    }
                    ],
                    "preference" : [
                    {
                        "data" : "170"
                    }
                    ],
                    "age" : [
                    {
                        "data" : "1d 03:16:30",
                        "attributes" : {"junos:seconds" : "98190"}
                    }
                    ],
                    "med" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "local-preference" : [
                    {
                        "data" : "100"
                    }
                    ],
                    "as-path" : [
                    {
                        "data" : "I"
                    }
                    ],
                    "validation-state" : [
                    {
                        "data" : "unverified"
                    }
                    ],
                    "nh" : [
                    {
                        "selected-next-hop" : [
                        {
                            "data" : [null]
                        }
                        ],
                        "to" : [
                        {
                            "data" : "10.10.50.2"
                        }
                        ],
                        "via" : [
                        {
                            "data" : "xe-0/0/1.0"
                        }
                        ]
                    }
                    ]
                }
                ]
            }
            ]
        },
        {
            "table-name" : [
            {
                "data" : "cust10.inet.0"
            }
            ],
            "destination-count" : [
            {
                "data" : "1"
            }
            ],
            "total-route-count" : [
            {
                "data" : "1"
            }
            ],
            "active-route-count" : [
            {
                "data" : "1"
            }
            ],
            "holddown-route-count" : [
            {
                "data" : "0"
            }
            ],
            "hidden-route-count" : [
            {
                "data" : "0"
            }
            ]
        },
        {
            "table-name" : [
            {
                "data" : "cust20.inet.0"
            }
            ],
            "destination-count" : [
            {
                "data" : "1"
            }
            ],
            "total-route-count" : [
            {
                "data" : "1"
            }
            ],
            "active-route-count" : [
            {
                "data" : "1"
            }
            ],
            "holddown-route-count" : [
            {
                "data" : "0"
            }
            ],
            "hidden-route-count" : [
            {
                "data" : "0"
            }
            ]
        },
        {
            "table-name" : [
            {
                "data" : "inet6.0"
            }
            ],
            "destination-count" : [
            {
                "data" : "2"
            }
            ],
            "total-route-count" : [
            {
                "data" : "2"
            }
            ],
            "active-route-count" : [
            {
                "data" : "2"
            }
            ],
            "holddown-route-count" : [
            {
                "data" : "0"
            }
            ],
            "hidden-route-count" : [
            {
                "data" : "0"
            }
            ]
        }
        ]
    }
    ]
}

{master:0}
    """
    routes = parse_show_route_protocol_bgp_display_json(text)
    assert routes == [
        JunosBgpRoute(
            network="10.10.10.0/24",
            vrf="default",
            preference=170,
            origin_protocol="BGP",
            next_hop_ip="10.10.50.1",
            next_hop_int="xe-0/0/0.0",
            metric=0,
            local_preference=100,
            as_path=(1,),
            origin_type="I",
            is_active=True,
        ),
        JunosBgpRoute(
            network="10.10.20.0/24",
            vrf="default",
            preference=170,
            next_hop_ip="10.10.50.2",
            next_hop_int="xe-0/0/1.0",
            origin_protocol="BGP",
            metric=0,
            local_preference=100,
            as_path=(),
            origin_type="I",
            is_active=False,
        ),
    ]


def test_parse_show_route_protocol_bgp_detail_with_communities() -> None:
    # `show route protocol bgp detail | display json` differs from the brief
    # form in three places this test covers:
    #   1. rt-destination is bare ("10.10.10.0") and rt-prefix-length is its
    #      own field instead of the "10.10.10.0/24" combined string.
    #   2. as-path data is prefixed with "AS path: ".
    #   3. The communities array is present, carrying standard communities
    #      under "community" and extended communities (route targets) under
    #      "extended-community".
    text = """
    {
    "route-information" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/junos/25.4R0/junos-routing"},
        "route-table" : [
        {
            "table-name" : [{"data" : "inet.0"}],
            "rt" : [
            {
                "attributes" : {"junos:style" : "detail"},
                "rt-destination" : [{"data" : "10.10.10.0"}],
                "rt-prefix-length" : [{"data" : "24"}],
                "rt-entry" : [
                {
                    "active-tag" : [{"data" : "*"}],
                    "protocol-name" : [{"data" : "BGP"}],
                    "preference" : [{"data" : "170"}],
                    "med" : [{"data" : "0"}],
                    "local-preference" : [{"data" : "100"}],
                    "as-path" : [{"data" : "AS path: 1 I"}],
                    "communities" : [
                    {
                        "community" : [
                            {"data" : "65001:100"},
                            {"data" : "no-export"}
                        ],
                        "extended-community" : [
                            {"data" : "target:65001:200"},
                            {"data" : "target:672277L:36867"}
                        ]
                    }
                    ],
                    "nh" : [
                    {
                        "to" : [{"data" : "10.10.50.1"}],
                        "via" : [{"data" : "xe-0/0/0.0"}]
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
    routes = parse_show_route_protocol_bgp_display_json(text)
    assert routes == [
        JunosBgpRoute(
            network="10.10.10.0/24",
            vrf="default",
            preference=170,
            origin_protocol="BGP",
            next_hop_ip="10.10.50.1",
            next_hop_int="xe-0/0/0.0",
            metric=0,
            local_preference=100,
            as_path=(1,),
            origin_type="I",
            is_active=True,
            # Standard communities ("community") and extended communities
            # ("extended-community", e.g. route targets) are both collected;
            # the device emits route targets only under extended-community.
            communities=(
                "65001:100",
                "no-export",
                "target:65001:200",
                "target:672277L:36867",
            ),
        ),
    ]


def test_parse_nhh_discard_route() -> None:
    """Routes with next-hop discard/reject have nhh instead of nh."""
    text = """
    {
    "route-information" : [
    {
        "route-table" : [
        {
            "table-name" : [{ "data" : "inet.0" }],
            "destination-count" : [{ "data" : "1" }],
            "total-route-count" : [{ "data" : "1" }],
            "active-route-count" : [{ "data" : "1" }],
            "holddown-route-count" : [{ "data" : "0" }],
            "hidden-route-count" : [{ "data" : "0" }],
            "rt" : [
            {
                "attributes" : {"junos:style" : "detail"},
                "rt-destination" : [{ "data" : "10.50.21.0" }],
                "rt-prefix-length" : [{ "data" : "24" }],
                "rt-entry-count" : [{ "data" : "1", "attributes" : {"junos:format" : "1 entry"} }],
                "rt-entry" : [
                {
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "preference" : [{ "data" : "170" }],
                    "local-preference" : [{ "data" : "100" }],
                    "as-path" : [{ "data" : "AS path: 65001 I" }],
                    "nhh" : [
                    {
                        "attributes" : {"junos:indent" : "16"},
                        "nh-type" : [{ "data" : "Discard" }],
                        "nh-index" : [{ "data" : "0" }],
                        "nh-address" : [{ "data" : "0x91b9114" }],
                        "nh-reference-count" : [{ "data" : "2" }],
                        "nh-kernel-id" : [{ "data" : "0" }]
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
    routes = parse_show_route_protocol_bgp_display_json(text)
    assert len(routes) == 1
    r = routes[0]
    assert r.network == "10.50.21.0/24"
    assert r.next_hop_ip == "discard"
    assert r.next_hop_int == "discard"
    assert r.as_path == (65001,)
    assert r.is_active is True


def test_parse_metric_from_detail_form() -> None:
    """`show route protocol bgp detail | display json` puts MED in the
    `metric` key. The brief form puts it in `med`. Parser must read both."""
    text = """
    {
    "route-information" : [
    {
        "route-table" : [
        {
            "table-name" : [{ "data" : "inet.0" }],
            "destination-count" : [{ "data" : "1" }],
            "total-route-count" : [{ "data" : "1" }],
            "active-route-count" : [{ "data" : "1" }],
            "holddown-route-count" : [{ "data" : "0" }],
            "hidden-route-count" : [{ "data" : "0" }],
            "rt" : [
            {
                "attributes" : {"junos:style" : "detail"},
                "rt-destination" : [{ "data" : "10.50.61.0" }],
                "rt-prefix-length" : [{ "data" : "24" }],
                "rt-entry-count" : [{ "data" : "1", "attributes" : {"junos:format" : "1 entry"} }],
                "rt-entry" : [
                {
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "preference" : [{ "data" : "170" }],
                    "metric" : [{ "data" : "200" }],
                    "local-preference" : [{ "data" : "100" }],
                    "as-path" : [{ "data" : "AS path: 65001 I" }],
                    "nh" : [
                    {
                        "to" : [{ "data" : "10.0.12.0" }],
                        "via" : [{ "data" : "ge-0/0/0.0" }]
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
    routes = parse_show_route_protocol_bgp_display_json(text)
    assert len(routes) == 1
    assert routes[0].metric == 200


def test_get_as_path() -> None:
    assert _get_as_path("I") == ((), "I")
    assert _get_as_path("1 2 I") == ((1, 2), "I")
    assert _get_as_path("1 2 E") == ((1, 2), "E")
    assert _get_as_path("1 2 ?") == ((1, 2), "?")
    # `detail | display json` prefixes the AS path with "AS path: ".
    assert _get_as_path("AS path: 65001 I") == ((65001,), "I")
    assert _get_as_path("AS path: I") == ((), "I")
    # Aggregate routes append the AGGREGATOR attribute on a second line.
    assert _get_as_path("AS path: 65001 I\nAggregator: 65001 1.1.1.1") == (
        (65001,),
        "I",
    )
    # Reflected routes flag the path "(Originator)" and append the
    # CLUSTER_LIST and ORIGINATOR_ID attributes.
    assert _get_as_path(
        "AS path: ?  (Originator)\n"
        "Cluster list:  10.255.1.3 10.255.1.4\n"
        "Originator ID: 10.255.0.1"
    ) == ((), "?")
    # Confederation segments: one tuple per confederation AS, as Batfish renders them.
    assert _get_as_path("AS path: (65001) I") == (((65001,),), "I")
    assert _get_as_path("(65001) 65100 65200 I") == (((65001,), 65100, 65200), "I")
    assert _get_as_path("(65001 65002) 7 I") == (((65001,), (65002,), 7), "I")
    assert _get_as_path("65100 (65002) I") == ((65100, (65002,)), "I")


def test_convert_active() -> None:
    active_tag = "*"
    result = convert_active(active_tag)
    assert result is True

    active_tag = None
    result = convert_active(active_tag)
    assert result is False


def _detail_route_json(peer_as: str | None, local_as: str | None) -> str:
    """A one-route `show route protocol bgp detail | display json` output."""
    entry: dict = {
        "active-tag": [{"data": "*"}],
        "protocol-name": [{"data": "BGP"}],
        "preference": [{"data": "170"}],
        "local-preference": [{"data": "100"}],
        "as-path": [{"data": "AS path: 65001 I"}],
        "nh": [{"to": [{"data": "10.0.12.0"}], "via": [{"data": "ge-0/0/0.0"}]}],
    }
    if peer_as is not None:
        entry["peer-as"] = [{"data": peer_as}]
    if local_as is not None:
        entry["local-as"] = [{"data": local_as}]
    route = {
        "attributes": {"junos:style": "detail"},
        "rt-destination": [{"data": "10.50.61.0"}],
        "rt-prefix-length": [{"data": "24"}],
        "rt-entry": [entry],
    }
    table = {"table-name": [{"data": "inet.0"}], "rt": [route]}
    return json.dumps({"route-information": [{"route-table": [table]}]})


def test_parse_is_ibgp_same_peer_and_local_as() -> None:
    (route,) = parse_show_route_protocol_bgp_display_json(
        _detail_route_json("200", "200")
    )
    assert route.is_ibgp is True


def test_parse_is_ibgp_different_peer_and_local_as() -> None:
    (route,) = parse_show_route_protocol_bgp_display_json(
        _detail_route_json("65001", "200")
    )
    assert route.is_ibgp is False


def test_parse_is_ibgp_unknown_without_peer_and_local_as() -> None:
    (route,) = parse_show_route_protocol_bgp_display_json(
        _detail_route_json(None, None)
    )
    assert route.is_ibgp is None


def test_get_aggregator() -> None:
    assert _get_aggregator("AS path: 65001 I") is None
    assert _get_aggregator("AS path: 65001 I\nAggregator: 65500 10.0.0.1") == (
        65500,
        "10.0.0.1",
    )
    assert (
        _get_aggregator(
            "AS path: ?  (Originator)\nCluster list:  10.255.1.3\n"
            "Originator ID: 10.255.0.1"
        )
        is None
    )


def test_parse_detail_communities_repeated_community_key() -> None:
    # A route with standard, extended and large communities is printed with
    # two "community" keys, standard before "extended-community" and large
    # after it (as vJunos-router 25.4R1.12 does). Both must be kept.
    text = """
    {
    "route-information" : [
    {
        "route-table" : [
        {
            "table-name" : [{"data" : "inet.0"}],
            "rt" : [
            {
                "rt-destination" : [{"data" : "10.1.1.0"}],
                "rt-prefix-length" : [{"data" : "24"}],
                "rt-entry" : [
                {
                    "active-tag" : [{"data" : "*"}],
                    "protocol-name" : [{"data" : "BGP"}],
                    "preference" : [{"data" : "170"}],
                    "local-preference" : [{"data" : "100"}],
                    "as-path" : [{"data" : "AS path: 65001 I"}],
                    "communities" : [
                    {
                        "community" : [
                            {"data" : "0:100"},
                            {"data" : "65000:100"}
                        ],
                        "extended-community" : [
                            {"data" : "target:65000:100"}
                        ],
                        "community" : [
                            {"data" : "large:65000:1:2"}
                        ]
                    }
                    ],
                    "nh" : [
                    {
                        "to" : [{"data" : "10.0.12.0"}],
                        "via" : [{"data" : "ge-0/0/0.0"}]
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
    routes = parse_show_route_protocol_bgp_display_json(text)
    assert len(routes) == 1
    assert routes[0].communities == (
        "0:100",
        "65000:100",
        "large:65000:1:2",
        "target:65000:100",
    )


def _multipath_entry(flag: str, gateway: str, next_hops: list[str]) -> dict:
    return {
        "active-tag": [{} if flag.endswith("Contrib") else {"data": "*"}],
        "protocol-name": [{"data": "BGP"}],
        "preference": [{"data": "170"}],
        "local-preference": [{"data": "100"}],
        "as-path": [{"data": "AS path: 65001 I"}],
        "bgp-rt-flag": [{"data": flag}],
        "gateway": [{"data": gateway}],
        "nh": [
            {"to": [{"data": nh}], "via": [{"data": "ge-0/0/0.0"}]} for nh in next_hops
        ],
    }


@pytest.mark.parametrize(
    "gateways_and_next_hops, expected",
    [
        # The contributor's next hop is listed on the active entry too.
        (
            [("10.0.0.1", ["10.0.0.1", "10.0.0.3"]), ("10.0.0.3", ["10.0.0.3"])],
            [["10.0.0.1"], ["10.0.0.3"]],
        ),
        # A contributor with the active entry's own gateway takes nothing away.
        (
            [("10.0.0.1", ["10.0.0.1", "10.0.0.3"]), ("10.0.0.1", ["10.0.0.1"])],
            [["10.0.0.1", "10.0.0.3"], ["10.0.0.1"]],
        ),
        # Recursive routes: the next hops are not the contributor's gateway.
        (
            [
                ("192.0.2.1", ["10.0.0.1", "10.0.0.3"]),
                ("192.0.2.2", ["10.0.0.1", "10.0.0.3"]),
            ],
            [["10.0.0.1", "10.0.0.3"], ["10.0.0.1", "10.0.0.3"]],
        ),
    ],
)
def test_parse_detail_multipath_next_hops(
    gateways_and_next_hops: list[tuple[str, list[str]]],
    expected: list[list[str]],
) -> None:
    (active_gateway, active_nhs), (contrib_gateway, contrib_nhs) = (
        gateways_and_next_hops
    )
    route = {
        "rt-destination": [{"data": "10.50.61.0"}],
        "rt-prefix-length": [{"data": "24"}],
        "rt-entry": [
            _multipath_entry("Accepted Multipath", active_gateway, active_nhs),
            _multipath_entry("Accepted MultipathContrib", contrib_gateway, contrib_nhs),
        ],
    }
    table = {"table-name": [{"data": "inet.0"}], "rt": [route]}
    routes = parse_show_route_protocol_bgp_display_json(
        json.dumps({"route-information": [{"route-table": [table]}]})
    )
    assert [
        [r.next_hop_ip for r in routes if r.is_active is active]
        for active in (True, False)
    ] == expected


def test_parse_evpn_type5_communities() -> None:
    """Communities of the active entry of each type 5 route in bgp.evpn.0."""
    # Junos repeats the "community" key around "extended-community".
    text = """
{"route-information": [{"route-table": [
  {"table-name": [{"data": "bgp.evpn.0"}], "rt": [
    {"rt-destination": [{"data": "5:10.255.0.1:2::0::10.2.1.0::24"}],
     "rt-entry": [
       {"active-tag": [{"data": "*"}],
        "communities": [{
          "community": [{"data": "65000:100"}],
          "extended-community": [{"data": "target:65000:22"}],
          "community": [{"data": "large:65000:1:1"}]}]},
       {"active-tag": [{}],
        "communities": [{"community": [{"data": "65000:999"}]}]}]},
    {"rt-destination": [{"data": "5:10.255.0.1:2::0::10.2.2.0::24"}],
     "rt-entry": [{"active-tag": [{"data": "*"}]}]},
    {"rt-destination": [{"data": "5:10.255.0.1:2::0::10.2.3.0::24"}],
     "rt-entry": [{"active-tag": [{}]}]},
    {"rt-destination": [{"data": "3:10.255.0.1:2::100::10.255.0.1"}],
     "rt-entry": [{"active-tag": [{"data": "*"}]}]}]},
  {"table-name": [{"data": "TENANT.evpn.0"}], "rt": [
    {"rt-destination": [{"data": "5:10.255.0.9:2::0::10.9.0.0::24"}],
     "rt-entry": [{"active-tag": [{"data": "*"}]}]}]}
]}]}
{master:0}
"""
    assert parse_show_route_protocol_bgp_evpn_communities(text) == {
        ("10.255.0.1:2", "10.2.1.0/24"): (
            "65000:100",
            "large:65000:1:1",
            "target:65000:22",
        ),
        ("10.255.0.1:2", "10.2.2.0/24"): (),
    }
