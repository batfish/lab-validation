import json

import pytest

from lab_validation.parsers.junos.commands.routes import (
    _parse_as_path_with_origin,
    _parse_evpn_ethernet_segment_destination,
    _parse_evpn_type3_destination,
    _parse_evpn_type5_destination,
    convert_active,
    parse_show_route_display_json,
    parse_show_route_evpn_display_json,
    parse_show_route_evpn_ethernet_segment_display_json,
    parse_show_route_evpn_extensive_originated_as_paths,
    parse_show_route_evpn_inclusive_multicast_display_json,
)
from lab_validation.parsers.junos.models.routes import (
    JunosEvpnEthernetSegmentRoute,
    JunosEvpnInclusiveMulticastRoute,
    JunosEvpnRoute,
    JunosMainRibRoute,
)

# vSRX 21.3R1.9's answer for a routing table that does not exist: the message is
# not followed by a comma, and the object and its array are not closed.
_VSRX_NO_TABLE = """{
    "xnm:error" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/xnm/1.1/xnm",
                        "xmlns:xnm" : "http://xml.juniper.net/xnm/1.1/xnm"
                       },
        "source-daemon" : [
        {
            "data" : "routing"
        }
        ],
        "message" : [
        {
            "data" : "No routing tables matching specification."
        }
        ]
        "cli" : [
        {
            "banner" : [
            {
            }
            ]
        }
        ]
}
"""

# What vJunos-router, vJunos-switch, and vJunos Evolved print instead.
_VJUNOS_NO_TABLE = """{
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


# BGP configured, with or without "family evpn", and no EVPN route.
_NO_EVPN_ROUTES = """{
    "route-information" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/junos/25.4R0/junos-routing"}
    }
    ]
}
"""


@pytest.mark.parametrize("text", [_VSRX_NO_TABLE, _VJUNOS_NO_TABLE, _NO_EVPN_ROUTES])
def test_evpn_originated_as_paths_without_evpn(text: str) -> None:
    assert parse_show_route_evpn_extensive_originated_as_paths(text) == {}


def test_show_route_display_json() -> None:
    text = """
    {
    "route-information" : [
    {
        "route-table" : [
        {
            "table-name" : [
            {
                "data" : "inet.0"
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
                    "data" : "10.10.50.0/24"
                }
                ],
                "rt-entry" : [
                {
                    "active-tag" : [
                    {
                        "data" : "*"
                    }
                    ],
                    "protocol-name" : [
                    {
                        "data" : "Direct"
                    }
                    ],
                    "preference" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "nh" : [
                    {
                        "selected-next-hop" : [
                        {
                            "data" : [null]
                        }
                        ],
                        "via" : [
                        {
                            "data" : "xe-0/0/0.0"
                        }
                        ]
                    }
                    ]
                },
                {
                    "active-tag" : [
                    {
                        "data" : "*"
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
                    "data" : "10.10.50.2/32"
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
                        "data" : "Local"
                    }
                    ],
                    "preference" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "nh-type" : [
                    {
                        "data" : "Local"
                    }
                    ],
                    "nh" : [
                    {
                        "nh-local-interface" : [
                        {
                            "data" : "xe-0/0/0.0"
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
            "rt" : [
            {
                "attributes" : {"junos:style" : "brief"},
                "rt-destination" : [
                {
                    "data" : "1.1.6.10/32"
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
                        "data" : "Direct"
                    }
                    ],
                    "preference" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "nh" : [
                    {
                        "selected-next-hop" : [
                        {
                            "data" : [null]
                        }
                        ],
                        "via" : [
                        {
                            "data" : "lo0.10"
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
                "data" : "cust20.inet.0"
            }
            ],
            "rt" : [
            {
                "rt-destination" : [
                {
                    "data" : "1.1.6.20/32"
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
                        "data" : "Direct"
                    }
                    ],
                    "preference" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "nh" : [
                    {
                        "selected-next-hop" : [
                        {
                            "data" : [null]
                        }
                        ],
                        "via" : [
                        {
                            "data" : "lo0.20"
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
            ],
            "rt" : [
            {
                "attributes" : {"junos:style" : "brief"},
                "rt-destination" : [
                {
                    "data" : "ff02::2/128"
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
                        "data" : "INET6"
                    }
                    ],
                    "preference" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "age" : [
                    {
                        "data" : "2d 02:38:51",
                        "attributes" : {"junos:seconds" : "182331"}
                    }
                    ],
                    "nh-type" : [
                    {
                        "data" : "MultiRecv"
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

{master:0}
    """

    routes = parse_show_route_display_json(text)
    assert routes == [
        JunosMainRibRoute(
            vrf="default",
            network="10.10.10.0/24",
            protocol="BGP",
            admin=170,
            metric=0,
            next_hop_ip="10.10.50.1",
            next_hop_int="xe-0/0/0.0",
            nh_type=None,
            active=True,
        ),
        JunosMainRibRoute(
            vrf="default",
            network="10.10.50.0/24",
            protocol="Direct",
            admin=0,
            metric=None,
            next_hop_ip=None,
            next_hop_int="xe-0/0/0.0",
            nh_type=None,
            active=True,
        ),
        JunosMainRibRoute(
            vrf="default",
            network="10.10.50.0/24",
            protocol="BGP",
            admin=170,
            metric=0,
            next_hop_ip="10.10.50.1",
            next_hop_int="xe-0/0/0.0",
            nh_type=None,
            active=True,
        ),
        JunosMainRibRoute(
            vrf="default",
            network="10.10.50.2/32",
            protocol="Local",
            admin=0,
            metric=None,
            next_hop_ip=None,
            next_hop_int="xe-0/0/0.0",
            nh_type=None,
            active=True,
        ),
        JunosMainRibRoute(
            vrf="cust10",
            network="1.1.6.10/32",
            protocol="Direct",
            admin=0,
            metric=None,
            next_hop_ip=None,
            next_hop_int="lo0.10",
            nh_type=None,
            active=True,
        ),
        JunosMainRibRoute(
            vrf="cust20",
            network="1.1.6.20/32",
            protocol="Direct",
            admin=0,
            metric=None,
            next_hop_ip=None,
            next_hop_int="lo0.20",
            nh_type=None,
            active=True,
        ),
    ]


def test_show_route_display_json_static_null() -> None:
    text = """
{
  "route-information": [
    {
      "attributes": {
        "xmlns": "http://xml.juniper.net/junos/17.3R1/junos-routing"
      },
      "route-table": [
        {
          "comment": "keepalive",
          "table-name": [
            {
              "data": "DATA.inet.0"
            }
          ],
          "rt": [
            {
              "attributes": {
                "junos:style": "brief"
              },
              "rt-destination": [
                {
                  "data": "10.100.0.0/16"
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
                      "data": "Static"
                    }
                  ],
                  "preference": [
                    {
                      "data": "5"
                    }
                  ],
                  "age": [
                    {
                      "data": "06:14:46",
                      "attributes": {
                        "junos:seconds": "22486"
                      }
                    }
                  ],
                  "nh-type": [
                    {
                      "data": "Discard"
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

{master:0}
    """

    routes = parse_show_route_display_json(text)
    assert routes == [
        JunosMainRibRoute(
            vrf="DATA",
            network="10.100.0.0/16",
            protocol="Static",
            admin=5,
            metric=None,
            next_hop_ip=None,
            next_hop_int=None,
            nh_type="Discard",
            active=True,
        ),
    ]


def test_show_route_display_json_static_tag() -> None:
    """Static routes inheriting a defaults block carry tag/preference/metric.

    A static route whose attributes come from `routing-options static
    defaults { preference; metric; tag; }` reports those values in the
    rt-entry. The parser must surface the tag.
    """
    text = """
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
              "rt-destination": [
                {
                  "data": "10.200.0.0/24"
                }
              ],
              "rt-entry": [
                {
                  "active-tag": [
                    {
                      "data": "*"
                    }
                  ],
                  "protocol-name": [
                    {
                      "data": "Static"
                    }
                  ],
                  "preference": [
                    {
                      "data": "50"
                    }
                  ],
                  "metric": [
                    {
                      "data": "100"
                    }
                  ],
                  "rt-tag": [
                    {
                      "data": "1000"
                    }
                  ],
                  "nh-type": [
                    {
                      "data": "Discard"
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

{master:0}
    """

    routes = parse_show_route_display_json(text)
    assert routes == [
        JunosMainRibRoute(
            vrf="default",
            network="10.200.0.0/24",
            protocol="Static",
            admin=50,
            metric=100,
            next_hop_ip=None,
            next_hop_int=None,
            nh_type="Discard",
            active=True,
            tag=1000,
        ),
    ]


def test_show_route_display_json_no_tag_is_none() -> None:
    """Routes with no tag field parse with tag=None."""
    text = """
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
              "rt-destination": [
                {
                  "data": "10.0.0.0/24"
                }
              ],
              "rt-entry": [
                {
                  "active-tag": [
                    {
                      "data": "*"
                    }
                  ],
                  "protocol-name": [
                    {
                      "data": "Direct"
                    }
                  ],
                  "preference": [
                    {
                      "data": "0"
                    }
                  ],
                  "nh": [
                    {
                      "via": [
                        {
                          "data": "ge-0/0/0.0"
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

    routes = parse_show_route_display_json(text)
    assert routes == [
        JunosMainRibRoute(
            vrf="default",
            network="10.0.0.0/24",
            protocol="Direct",
            admin=0,
            metric=None,
            next_hop_ip=None,
            next_hop_int="ge-0/0/0.0",
            nh_type=None,
            active=True,
            tag=None,
        ),
    ]


def test_show_route_display_json_aggregate() -> None:
    text = """
{
  "route-information": [
    {
      "attributes": {
        "xmlns": "http://xml.juniper.net/junos/17.3R1/junos-routing"
      },
      "route-table": [
        {
          "comment": "keepalive",
          "table-name": [
            {
              "data": "DATA.inet.0"
            }
          ],
          "rt": [
            {
              "attributes": {
                "junos:style": "brief"
              },
              "rt-destination": [
                {
                  "data": "10.100.0.0/16"
                }
              ],
              "rt-entry": [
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
                        "data" : "Aggregate"
                    }
                    ],
                    "preference" : [
                    {
                        "data" : "130"
                    }
                    ],
                    "age" : [
                    {
                        "data" : "00:00:46",
                        "attributes" : {"junos:seconds" : "46"}
                    }
                    ],
                    "nh-type" : [
                    {
                        "data" : "Reject"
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

{master:0}
    """

    routes = parse_show_route_display_json(text)
    assert routes == [
        JunosMainRibRoute(
            vrf="DATA",
            network="10.100.0.0/16",
            protocol="Aggregate",
            admin=130,
            metric=None,
            next_hop_ip=None,
            next_hop_int=None,
            nh_type="Reject",
            active=True,
        ),
    ]


def test_show_route_display_json_multiple_routes() -> None:
    # Test multiple routes from different next hop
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
               "data" : "27"
           }
           ],
           "total-route-count" : [
           {
               "data" : "33"
           }
           ],
           "active-route-count" : [
           {
               "data" : "27"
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
                   "data" : "192.168.123.2/32"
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
                       "data" : "00:02:15",
                       "attributes" : {"junos:seconds" : "135"}
                   }
                   ],
                   "local-preference" : [
                   {
                       "data" : "100"
                   }
                   ],
                   "as-path" : [
                   {
                       "data" : "65002 I"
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
                           "data" : "10.12.1.2"
                       }
                       ],
                       "via" : [
                       {
                           "data" : "xe-0/0/1.0"
                       }
                       ]
                   }
                   ]
               },
               {
                   "active-tag" : [
                   {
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
                       "data" : "00:01:09",
                       "attributes" : {"junos:seconds" : "69"}
                   }
                   ],
                   "local-preference" : [
                   {
                       "data" : "100"
                   }
                   ],
                   "as-path" : [
                   {
                       "data" : "65002 I"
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
                           "data" : "10.12.2.2"
                       }
                       ],
                       "via" : [
                       {
                           "data" : "xe-0/0/2.0"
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

    routes = parse_show_route_display_json(text)
    assert routes == [
        JunosMainRibRoute(
            vrf="default",
            network="192.168.123.2/32",
            protocol="BGP",
            admin=170,
            metric=None,
            next_hop_ip="10.12.1.2",
            next_hop_int="xe-0/0/1.0",
            nh_type=None,
            active=True,
        ),
        JunosMainRibRoute(
            vrf="default",
            network="192.168.123.2/32",
            protocol="BGP",
            admin=170,
            metric=None,
            next_hop_ip="10.12.2.2",
            next_hop_int="xe-0/0/2.0",
            nh_type=None,
            active=False,
        ),
    ]


def test_convert_active() -> None:
    assert convert_active("*") is True
    assert convert_active(None) is False


def test_convert_active_evpn_tags() -> None:
    # @ = routing use only (EVPN routes contribute to routing but not FIB)
    assert convert_active("@") is True
    # # = forwarding use only
    assert convert_active("#") is True


def test_parse_evpn_type5_destination() -> None:
    # Standard Type 5 with RD and /24 prefix
    assert _parse_evpn_type5_destination(
        "5:172.16.0.100:10000::0::192.168.99.0::24"
    ) == ("172.16.0.100:10000", "192.168.99.0/24")

    # Type 5 with /31 prefix
    assert _parse_evpn_type5_destination("5:172.16.0.100:10000::0::10.99.0.0::31") == (
        "172.16.0.100:10000",
        "10.99.0.0/31",
    )

    # Non-Type-5 destinations are skipped
    assert _parse_evpn_type5_destination("2:172.16.0.100:1::00::0") is None
    assert _parse_evpn_type5_destination("1:10.0.0.1:0::0011::0") is None

    # Malformed (too few :: parts)
    assert _parse_evpn_type5_destination("5:bad") is None


def test_parse_as_path_with_origin() -> None:
    # eBGP path with IGP origin
    assert _parse_as_path_with_origin("65100 65200 I") == ((65100, 65200), "I")

    # Empty path with IGP origin (locally originated)
    assert _parse_as_path_with_origin("I") == ((), "I")

    # EGP origin
    assert _parse_as_path_with_origin("65001 E") == ((65001,), "E")

    # Incomplete origin
    assert _parse_as_path_with_origin("65001 65002 ?") == ((65001, 65002), "?")

    # Empty string defaults to IGP
    assert _parse_as_path_with_origin("") == ((), "I")

    # Whitespace-only defaults to IGP
    assert _parse_as_path_with_origin("   ") == ((), "I")


def test_parse_show_route_evpn_display_json() -> None:
    """Parse EVPN Type 5 routes from real node1-1 show route output.

    Data from junos_evpn_type5 lab: node1-1 receives two EVPN routes
    via iBGP from node2-1 (route reflector). The bgp.evpn.0 table
    has two Type 5 routes with RD 172.16.0.100:10000, one with AS
    path 65100 65200 and one locally originated (empty AS path).
    The TENANT-A.evpn.0 table has the same routes but should be
    skipped (only bgp.evpn.0 is parsed to avoid double-counting).
    """
    text = """{
    "route-information" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/junos/25.4R0/junos-routing"},
        "route-table" : [
        {
            "table-name" : [{ "data" : "inet.0" }],
            "rt" : [
            {
                "rt-destination" : [{ "data" : "172.16.0.1/32" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "preference" : [{ "data" : "170" }],
                    "nh" : [{ "to" : [{ "data" : "172.16.254.9" }], "via" : [{ "data" : "ge-0/0/1.0" }] }]
                }]
            }
            ]
        },
        {
            "table-name" : [{ "data" : "bgp.evpn.0" }],
            "rt" : [
            {
                "rt-destination" : [{ "data" : "5:172.16.0.100:10000::0::192.168.99.0::24" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "preference" : [{ "data" : "170" }],
                    "local-preference" : [{ "data" : "100" }],
                    "as-path" : [{ "data" : "65100 65200 I" }],
                    "nh" : [{
                        "to" : [{ "data" : "172.16.254.1" }],
                        "via" : [{ "data" : "ge-0/0/1.0" }]
                    }]
                }]
            },
            {
                "rt-destination" : [{ "data" : "5:172.16.0.100:10000::0::10.99.0.0::31" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "preference" : [{ "data" : "170" }],
                    "local-preference" : [{ "data" : "100" }],
                    "as-path" : [{ "data" : "I" }],
                    "nh" : [{
                        "to" : [{ "data" : "172.16.254.1" }],
                        "via" : [{ "data" : "ge-0/0/1.0" }]
                    }]
                }]
            }
            ]
        },
        {
            "table-name" : [{ "data" : "TENANT-A.evpn.0" }],
            "rt" : [
            {
                "rt-destination" : [{ "data" : "5:172.16.0.100:10000::0::192.168.99.0::24" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "EVPN" }],
                    "preference" : [{ "data" : "170" }],
                    "nh-type" : [{ "data" : "Fictitious" }]
                }]
            }
            ]
        }
        ]
    }
    ]
}
    """

    routes = parse_show_route_evpn_display_json(text)
    assert routes == [
        JunosEvpnRoute(
            network="192.168.99.0/24",
            route_distinguisher="172.16.0.100:10000",
            vrf="default",
            protocol="BGP",
            next_hop_ip="172.16.254.1",
            next_hop_int="ge-0/0/1.0",
            active=True,
            admin=170,
            local_preference=100,
            as_path=(65100, 65200),
            origin_type="I",
        ),
        JunosEvpnRoute(
            network="10.99.0.0/31",
            route_distinguisher="172.16.0.100:10000",
            vrf="default",
            protocol="BGP",
            next_hop_ip="172.16.254.1",
            next_hop_int="ge-0/0/1.0",
            active=True,
            admin=170,
            local_preference=100,
            as_path=(),
            origin_type="I",
        ),
    ]


def test_parse_show_route_evpn_skips_inactive() -> None:
    """Inactive EVPN routes (e.g., backup paths) are skipped."""
    text = """{
    "route-information" : [
    {
        "route-table" : [
        {
            "table-name" : [{ "data" : "bgp.evpn.0" }],
            "rt" : [
            {
                "rt-destination" : [{ "data" : "5:172.16.0.100:10000::0::10.0.0.0::24" }],
                "rt-entry" : [
                {
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "preference" : [{ "data" : "170" }],
                    "as-path" : [{ "data" : "65001 I" }],
                    "nh" : [{ "to" : [{ "data" : "10.0.0.1" }], "via" : [{ "data" : "ge-0/0/0.0" }] }]
                },
                {
                    "active-tag" : [{}],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "preference" : [{ "data" : "170" }],
                    "as-path" : [{ "data" : "65002 I" }],
                    "nh" : [{ "to" : [{ "data" : "10.0.0.2" }], "via" : [{ "data" : "ge-0/0/1.0" }] }]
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
    routes = parse_show_route_evpn_display_json(text)
    assert len(routes) == 1
    assert routes[0].next_hop_ip == "10.0.0.1"


def test_parse_show_route_evpn_skips_non_type5() -> None:
    """Non-Type-5 EVPN routes (Type 2 MAC/IP) are skipped."""
    text = """{
    "route-information" : [
    {
        "route-table" : [
        {
            "table-name" : [{ "data" : "bgp.evpn.0" }],
            "rt" : [
            {
                "rt-destination" : [{ "data" : "2:172.16.0.100:1::0::aa:bb:cc:00:11:22" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "preference" : [{ "data" : "170" }],
                    "as-path" : [{ "data" : "I" }],
                    "nh" : [{ "to" : [{ "data" : "10.0.0.1" }], "via" : [{ "data" : "ge-0/0/0.0" }] }]
                }]
            },
            {
                "rt-destination" : [{ "data" : "5:172.16.0.100:10000::0::10.0.0.0::24" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "preference" : [{ "data" : "170" }],
                    "as-path" : [{ "data" : "65001 I" }],
                    "nh" : [{ "to" : [{ "data" : "10.0.0.1" }], "via" : [{ "data" : "ge-0/0/0.0" }] }]
                }]
            }
            ]
        }
        ]
    }
    ]
}
    """
    routes = parse_show_route_evpn_display_json(text)
    assert len(routes) == 1
    assert routes[0].network == "10.0.0.0/24"


def test_parse_show_route_evpn_no_evpn_table() -> None:
    """Show route output with no bgp.evpn.0 table returns empty list."""
    text = """{
    "route-information" : [
    {
        "route-table" : [
        {
            "table-name" : [{ "data" : "inet.0" }],
            "rt" : [
            {
                "rt-destination" : [{ "data" : "10.0.0.0/24" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "Direct" }],
                    "preference" : [{ "data" : "0" }],
                    "nh" : [{ "via" : [{ "data" : "ge-0/0/0.0" }] }]
                }]
            }
            ]
        }
        ]
    }
    ]
}
    """
    routes = parse_show_route_evpn_display_json(text)
    assert routes == []


def test_parse_show_route_evpn_locally_originated() -> None:
    """Locally originated EVPN routes (protocol=EVPN, nh-type=Fictitious)
    have no next-hop, and Junos prints no AS path for them, so their AS
    path and origin are not known. These appear in bgp.evpn.0 on the
    originating PE (e.g., router1 in junos_evpn_type5 lab).
    """
    text = """{
    "route-information" : [
    {
        "route-table" : [
        {
            "table-name" : [{ "data" : "bgp.evpn.0" }],
            "rt" : [
            {
                "rt-destination" : [{ "data" : "5:172.16.0.100:10000::0::192.168.99.0::24" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "EVPN" }],
                    "preference" : [{ "data" : "170" }],
                    "nh-type" : [{ "data" : "Fictitious" }]
                }]
            }
            ]
        }
        ]
    }
    ]
}
    """
    routes = parse_show_route_evpn_display_json(text)
    assert routes == [
        JunosEvpnRoute(
            network="192.168.99.0/24",
            route_distinguisher="172.16.0.100:10000",
            vrf="default",
            protocol="EVPN",
            next_hop_ip=None,
            next_hop_int=None,
            active=True,
            admin=170,
            local_preference=None,
            as_path=None,
            origin_type=None,
        ),
    ]


def test_parse_evpn_ethernet_segment_destination() -> None:
    assert _parse_evpn_ethernet_segment_destination(
        "1:10.255.0.2:0::112233445566778899::FFFF:FFFF/192"
    ) == (1, "10.255.0.2:0", "00112233445566778899")
    assert _parse_evpn_ethernet_segment_destination(
        "1:10.255.0.2:100::112233445566778899::0/192"
    ) == (1, "10.255.0.2:100", "00112233445566778899")
    assert _parse_evpn_ethernet_segment_destination(
        "4:10.255.0.2:0::112233445566778899:10.255.0.2/296"
    ) == (4, "10.255.0.2:0", "00112233445566778899")
    # A type 05 ESI Junos derives for EVPN-VXLAN (junos_evpn_type5 lab).
    assert _parse_evpn_ethernet_segment_destination(
        "1:172.16.0.2:0::050000fdea0000277400::FFFF:FFFF/192"
    ) == (1, "172.16.0.2:0", "050000fdea0000277400")
    assert (
        _parse_evpn_ethernet_segment_destination(
            "3:10.255.0.2:100::100::10.255.0.2/248"
        )
        is None
    )
    assert (
        _parse_evpn_ethernet_segment_destination(
            "5:172.16.0.100:10000::0::192.168.99.0::24"
        )
        is None
    )


def test_parse_show_route_evpn_ethernet_segment_display_json() -> None:
    def rt(dest: str, protocol: str, active: str | None) -> dict:
        entry: dict = {
            "active-tag": [{"data": active}] if active else [{}],
            "protocol-name": [{"data": protocol}],
            "preference": [{"data": "170"}],
        }
        return {"rt-destination": [{"data": dest}], "rt-entry": [entry]}

    text = json.dumps(
        {
            "route-information": [
                {
                    "route-table": [
                        {
                            "table-name": [{"data": "bgp.evpn.0"}],
                            "rt": [
                                rt(
                                    "4:10.255.0.1:0::112233445566778899:10.255.0.1/296",
                                    "BGP",
                                    "*",
                                ),
                                rt("3:10.255.0.1:100::100::10.255.0.1/248", "BGP", "*"),
                                rt(
                                    "1:10.255.0.1:100::112233445566778899::0/192",
                                    "BGP",
                                    None,
                                ),
                            ],
                        },
                        {
                            "table-name": [{"data": "EVPN100.evpn.0"}],
                            "rt": [
                                rt(
                                    "1:10.255.0.1:100::112233445566778899::0/192",
                                    "BGP",
                                    "*",
                                )
                            ],
                        },
                    ]
                }
            ]
        }
    )
    assert parse_show_route_evpn_ethernet_segment_display_json(text) == [
        JunosEvpnEthernetSegmentRoute(
            route_type=4,
            route_distinguisher="10.255.0.1:0",
            esi="00112233445566778899",
            destination="4:10.255.0.1:0::112233445566778899:10.255.0.1",
            protocol="BGP",
        )
    ]


def test_parse_evpn_type3_destination() -> None:
    assert _parse_evpn_type3_destination("3:10.255.0.2:100::100::10.255.0.2/248") == (
        "10.255.0.2:100",
        100,
        "10.255.0.2",
    )
    # As `show route | display json` prints it, without the length.
    assert _parse_evpn_type3_destination("3:172.16.0.1:1::10100::172.16.0.1") == (
        "172.16.0.1:1",
        10100,
        "172.16.0.1",
    )
    assert (
        _parse_evpn_type3_destination("1:10.255.0.2:100::112233445566778899::0/192")
        is None
    )
    assert (
        _parse_evpn_type3_destination("5:172.16.0.100:10000::0::192.168.99.0::24")
        is None
    )


def test_parse_show_route_evpn_inclusive_multicast_display_json() -> None:
    def rt(dest: str, protocol: str, active: str | None) -> dict:
        entry: dict = {
            "active-tag": [{"data": active}] if active else [{}],
            "protocol-name": [{"data": protocol}],
            "preference": [{"data": "170"}],
        }
        return {"rt-destination": [{"data": dest}], "rt-entry": [entry]}

    text = json.dumps(
        {
            "route-information": [
                {
                    "route-table": [
                        {
                            "table-name": [{"data": "bgp.evpn.0"}],
                            "rt": [
                                rt("3:10.255.0.1:100::100::10.255.0.1", "EVPN", "*"),
                                rt("3:10.255.0.2:100::100::10.255.0.2", "BGP", "*"),
                                rt("3:10.255.0.3:100::100::10.255.0.3", "BGP", None),
                                rt(
                                    "4:10.255.0.1:0::112233445566778899:10.255.0.1",
                                    "EVPN",
                                    "*",
                                ),
                            ],
                        },
                        {
                            "table-name": [{"data": "EVPN100.evpn.0"}],
                            "rt": [rt("3:10.255.0.2:100::100::10.255.0.2", "BGP", "*")],
                        },
                    ]
                }
            ]
        }
    )
    assert parse_show_route_evpn_inclusive_multicast_display_json(text) == [
        JunosEvpnInclusiveMulticastRoute(
            route_distinguisher="10.255.0.1:100",
            ethernet_tag=100,
            originator_ip="10.255.0.1",
            destination="3:10.255.0.1:100::100::10.255.0.1",
            protocol="EVPN",
        ),
        JunosEvpnInclusiveMulticastRoute(
            route_distinguisher="10.255.0.2:100",
            ethernet_tag=100,
            originator_ip="10.255.0.2",
            destination="3:10.255.0.2:100::100::10.255.0.2",
            protocol="BGP",
        ),
    ]


def test_parse_show_route_evpn_extensive_originated_as_paths() -> None:
    """The extensive form prints the AS path the device holds for a type 5
    route it originates; received (BGP) entries and other route types are
    left out.
    """
    text = """{
    "route-information" : [
    {
        "route-table" : [
        {
            "table-name" : [{ "data" : "bgp.evpn.0" }],
            "rt" : [
            {
                "rt-destination" : [{ "data" : "5:10.255.0.1:10::0::192.168.99.0::24" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "EVPN" }],
                    "as-path" : [{ "data" : "AS path: 65200 I" }]
                }]
            },
            {
                "rt-destination" : [{ "data" : "5:10.255.0.1:10::0::10.99.0.0::31" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "EVPN" }],
                    "as-path" : [{ "data" : "AS path: I" }]
                }]
            },
            {
                "rt-destination" : [{ "data" : "5:10.255.0.2:10::0::10.0.0.0::24" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "BGP" }],
                    "as-path" : [{ "data" : "AS path: I" }]
                }]
            },
            {
                "rt-destination" : [{ "data" : "3:10.255.0.1:100::0::10.255.0.1" }],
                "rt-entry" : [{
                    "active-tag" : [{ "data" : "*" }],
                    "protocol-name" : [{ "data" : "EVPN" }],
                    "as-path" : [{ "data" : "AS path: I" }]
                }]
            }
            ]
        }
        ]
    }
    ]
}
    """
    assert parse_show_route_evpn_extensive_originated_as_paths(text) == {
        ("10.255.0.1:10", "192.168.99.0/24"): ((65200,), "I"),
        ("10.255.0.1:10", "10.99.0.0/31"): ((), "I"),
    }
