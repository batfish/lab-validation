import json

import pytest

from lab_validation.parsers.junos.commands.interfaces import (
    _get_admin,
    _get_admin_logical,
    _get_line,
    _inet_mtu,
    _to_bandwidth,
    parse_show_interfaces_json,
)
from lab_validation.parsers.junos.models.interfaces import (
    JunosInterface,
    JunosInterfaceState,
)


def test_get_admin() -> None:
    text_up = "up"
    status_up = _get_admin(text_up)
    assert status_up is True
    text_down = "down"
    status_down = _get_admin(text_down)
    assert status_down is False


def test_get_line() -> None:
    text_up = "up"
    status_up = _get_line(text_up)
    assert status_up is True
    text_down = "down"
    status_down = _get_line(text_down)
    assert status_down is False


def test_parse_show_interfaces_json_only_physical() -> None:
    """
    Testing ony physical interface parsing
    """

    text = """
    {
    "interface-information" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/junos/17.4R1/junos-interface",
                        "junos:style" : "normal"
                       },
        "physical-interface" : [
        {
            "name" : [
            {
                "data" : "gr-0/0/0"
            }
            ],
            "admin-status" : [
            {
                "data" : "up",
                "attributes" : {"junos:format" : "Enabled"}
            }
            ],
            "oper-status" : [
            {
                "data" : "up"
            }
            ],
            "local-index" : [
            {
                "data" : "645"
            }
            ],
            "snmp-index" : [
            {
                "data" : "504"
            }
            ],
            "if-type" : [
            {
                "data" : "GRE"
            }
            ],
            "link-level-type" : [
            {
                "data" : "GRE"
            }
            ],
            "mtu" : [
            {
                "data" : "Unlimited"
            }
            ],
            "speed" : [
            {
                "data" : "800mbps"
            }
            ],
            "if-device-flags" : [
            {
                "ifdf-present" : [
                {
                    "data" : [null]
                }
                ],
                "ifdf-running" : [
                {
                    "data" : [null]
                }
                ]
            }
            ],
            "ifd-specific-config-flags" : [
            {
            }
            ],
            "if-config-flags" : [
            {
                "iff-point-to-point" : [
                {
                    "data" : [null]
                }
                ],
                "iff-snmp-traps" : [
                {
                    "data" : [null]
                }
                ]
            }
            ],
            "traffic-statistics" : [
            {
                "attributes" : {"junos:style" : "brief"},
                "input-bps" : [
                {
                    "data" : "0"
                }
                ],
                "input-pps" : [
                {
                    "data" : "0"
                }
                ],
                "output-bps" : [
                {
                    "data" : "0"
                }
                ],
                "output-pps" : [
                {
                    "data" : "0"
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

    interfaces = parse_show_interfaces_json(text)
    assert interfaces == [
        JunosInterface(
            name="gr-0/0/0",
            state=JunosInterfaceState(admin=True, line=True),
            speed=_to_bandwidth("800mbps"),
            bandwidth=None,
            mtu="Unlimited",
            interface_type="Physical interface",
        )
    ]


def test_parse_show_interfaces_json_physical_logical() -> None:
    """
    Testing physical interface and it's logical interface
    """

    text = """
    {
    "interface-information" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/junos/17.4R1/junos-interface",
                        "junos:style" : "normal"
                       },
        "physical-interface" : [
        {
            "name" : [
            {
                "data" : "xe-0/0/0"
            }
            ],
            "admin-status" : [
            {
                "data" : "up",
                "attributes" : {"junos:format" : "Enabled"}
            }
            ],
            "oper-status" : [
            {
                "data" : "up"
            }
            ],
            "local-index" : [
            {
                "data" : "649"
            }
            ],
            "snmp-index" : [
            {
                "data" : "528"
            }
            ],
            "link-level-type" : [
            {
                "data" : "Ethernet"
            }
            ],
            "mtu" : [
            {
                "data" : "1514"
            }
            ],
            "sonet-mode" : [
            {
                "data" : "LAN-PHY"
            }
            ],
            "source-filtering" : [
            {
                "data" : "disabled"
            }
            ],
            "speed" : [
            {
                "data" : "10Gbps"
            }
            ],
            "duplex" : [
            {
                "data" : "Full-Duplex"
            }
            ],
            "eth-switch-error" : [
            {
                "data" : "none"
            }
            ],
            "bpdu-error" : [
            {
                "data" : "none"
            }
            ],
            "ld-pdu-error" : [
            {
                "data" : "none"
            }
            ],
            "eth-switch-error" : [
            {
                "data" : "none"
            }
            ],
            "l2pt-error" : [
            {
                "data" : "none"
            }
            ],
            "loopback" : [
            {
                "data" : "disabled"
            }
            ],
            "if-flow-control" : [
            {
                "data" : "disabled"
            }
            ],
            "if-media-type" : [
            {
                "data" : "Fiber"
            }
            ],
            "if-device-flags" : [
            {
                "ifdf-present" : [
                {
                    "data" : [null]
                }
                ],
                "ifdf-running" : [
                {
                    "data" : [null]
                }
                ]
            }
            ],
            "if-config-flags" : [
            {
                "iff-snmp-traps" : [
                {
                    "data" : [null]
                }
                ],
                "internal-flags" : [
                {
                    "data" : "0x4000"
                }
                ]
            }
            ],
            "if-media-flags" : [
            {
                "ifmf-none" : [
                {
                    "data" : [null]
                }
                ]
            }
            ],
            "physical-interface-cos-information" : [
            {
                "physical-interface-cos-hw-max-queues" : [
                {
                    "data" : "8"
                }
                ],
                "physical-interface-cos-use-max-queues" : [
                {
                    "data" : "8"
                }
                ]
            }
            ],
            "current-physical-address" : [
            {
                "data" : "02:05:86:71:a0:03"
            }
            ],
            "hardware-physical-address" : [
            {
                "data" : "02:05:86:71:a0:03"
            }
            ],
            "interface-flapped" : [
            {
                "data" : "2019-11-14 18:02:03 UTC (1d 03:19 ago)",
                "attributes" : {"junos:seconds" : "98347"}
            }
            ],
            "traffic-statistics" : [
            {
                "attributes" : {"junos:style" : "brief"},
                "input-bps" : [
                {
                    "data" : "0"
                }
                ],
                "input-pps" : [
                {
                    "data" : "0"
                }
                ],
                "output-bps" : [
                {
                    "data" : "0"
                }
                ],
                "output-pps" : [
                {
                    "data" : "0"
                }
                ]
            }
            ],
            "active-alarms" : [
            {
                "interface-alarms" : [
                {
                    "alarm-not-present" : [
                    {
                        "data" : [null]
                    }
                    ]
                }
                ]
            }
            ],
            "active-defects" : [
            {
                "interface-alarms" : [
                {
                    "alarm-not-present" : [
                    {
                        "data" : [null]
                    }
                    ]
                }
                ]
            }
            ],
            "ethernet-pcs-statistics" : [
            {
                "attributes" : {"junos:style" : "verbose"},
                "bit-error-seconds" : [
                {
                    "data" : "0"
                }
                ],
                "errored-blocks-seconds" : [
                {
                    "data" : "0"
                }
                ]
            }
            ],
            "ethernet-fec-mode" : [
            {
                "attributes" : {"junos:style" : "verbose"},
                "enabled_fec_mode" : [
                {
                }
                ]
            }
            ],
            "ethernet-fec-statistics" : [
            {
                "attributes" : {"junos:style" : "verbose"},
                "fec_ccw_count" : [
                {
                    "data" : "0"
                }
                ],
                "fec_nccw_count" : [
                {
                    "data" : "0"
                }
                ],
                "fec_ccw_error_rate" : [
                {
                    "data" : "0"
                }
                ],
                "fec_nccw_error_rate" : [
                {
                    "data" : "0"
                }
                ]
            }
            ],
            "interface-transmit-statistics" : [
            {
                "data" : "Disabled"
            }
            ],
            "logical-interface" : [
            {
                "name" : [
                {
                    "data" : "xe-0/0/0.0"
                }
                ],
                "local-index" : [
                {
                    "data" : "571"
                }
                ],
                "snmp-index" : [
                {
                    "data" : "541"
                }
                ],
                "if-config-flags" : [
                {
                    "iff-up" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "internal-flags" : [
                    {
                        "data" : "0x4004000"
                    }
                    ]
                }
                ],
                "encapsulation" : [
                {
                    "data" : "ENET2"
                }
                ],
                "policer-overhead" : [
                {
                }
                ],
                "traffic-statistics" : [
                {
                    "attributes" : {"junos:style" : "brief"},
                    "input-packets" : [
                    {
                        "data" : "11594"
                    }
                    ],
                    "output-packets" : [
                    {
                        "data" : "8359"
                    }
                    ]
                }
                ],
                "filter-information" : [
                {
                }
                ],
                "address-family" : [
                {
                    "address-family-name" : [
                    {
                        "data" : "inet"
                    }
                    ],
                    "mtu" : [
                    {
                        "data" : "1500"
                    }
                    ],
                    "max-local-cache" : [
                    {
                        "data" : "75000"
                    }
                    ],
                    "new-hold-limit" : [
                    {
                        "data" : "75000"
                    }
                    ],
                    "intf-curr-cnt" : [
                    {
                        "data" : "1"
                    }
                    ],
                    "intf-unresolved-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-dropcnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "address-family-flags" : [
                    {
                        "ifff-sendbcast-pkt-to-re" : [
                        {
                            "data" : [null]
                        }
                        ]
                    }
                    ],
                    "interface-address" : [
                    {
                        "ifa-flags" : [
                        {
                            "ifaf-current-preferred" : [
                            {
                                "data" : [null]
                            }
                            ],
                            "ifaf-current-primary" : [
                            {
                                "data" : [null]
                            }
                            ]
                        }
                        ],
                        "ifa-destination" : [
                        {
                            "data" : "10.10.50/24"
                        }
                        ],
                        "ifa-local" : [
                        {
                            "data" : "10.10.50.2"
                        }
                        ],
                        "ifa-broadcast" : [
                        {
                            "data" : "10.10.50.255"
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

{master:0}
    """

    interfaces = parse_show_interfaces_json(text)
    assert interfaces == [
        JunosInterface(
            name="xe-0/0/0",
            state=JunosInterfaceState(admin=True, line=True),
            speed=_to_bandwidth("10Gbps"),
            bandwidth=None,
            mtu="1514",
            interface_type="Physical interface",
        ),
        JunosInterface(
            name="xe-0/0/0.0",
            state=JunosInterfaceState(admin=True, line=True),
            speed=_to_bandwidth("10Gbps"),
            bandwidth=None,
            mtu="1500",
            interface_type="Logical interface",
        ),
    ]


def test_parse_show_interfaces_json_physical_multiple_logical() -> None:
    """
    Testing physical interface with multiple logical interfaces
    """

    text = """
    {
    "interface-information" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/junos/17.4R1/junos-interface",
                        "junos:style" : "normal"
                       },
        "physical-interface" : [
        {
            "name" : [
            {
                "data" : "lo0"
            }
            ],
            "admin-status" : [
            {
                "data" : "up",
                "attributes" : {"junos:format" : "Enabled"}
            }
            ],
            "oper-status" : [
            {
                "data" : "up"
            }
            ],
            "local-index" : [
            {
                "data" : "6"
            }
            ],
            "snmp-index" : [
            {
                "data" : "6"
            }
            ],
            "if-type" : [
            {
                "data" : "Loopback"
            }
            ],
            "mtu" : [
            {
                "data" : "Unlimited"
            }
            ],
            "if-device-flags" : [
            {
                "ifdf-present" : [
                {
                    "data" : [null]
                }
                ],
                "ifdf-running" : [
                {
                    "data" : [null]
                }
                ],
                "ifdf-loopback" : [
                {
                    "data" : [null]
                }
                ]
            }
            ],
            "ifd-specific-config-flags" : [
            {
            }
            ],
            "if-config-flags" : [
            {
                "iff-snmp-traps" : [
                {
                    "data" : [null]
                }
                ]
            }
            ],
            "if-media-flags" : [
            {
                "ifmf-none" : [
                {
                    "data" : [null]
                }
                ]
            }
            ],
            "interface-flapped" : [
            {
                "data" : "Never",
                "attributes" : {"junos:seconds" : "0"}
            }
            ],
            "traffic-statistics" : [
            {
                "attributes" : {"junos:style" : "brief"},
                "input-packets" : [
                {
                    "data" : "2630502"
                }
                ],
                "output-packets" : [
                {
                    "data" : "2630502"
                }
                ]
            }
            ],
            "logical-interface" : [
            {
                "name" : [
                {
                    "data" : "lo0.0"
                }
                ],
                "local-index" : [
                {
                    "data" : "552"
                }
                ],
                "snmp-index" : [
                {
                    "data" : "16"
                }
                ],
                "if-config-flags" : [
                {
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ]
                }
                ],
                "encapsulation" : [
                {
                    "data" : "Unspecified"
                }
                ],
                "policer-overhead" : [
                {
                }
                ],
                "traffic-statistics" : [
                {
                    "attributes" : {"junos:style" : "brief"},
                    "input-packets" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "output-packets" : [
                    {
                        "data" : "0"
                    }
                    ]
                }
                ],
                "filter-information" : [
                {
                }
                ],
                "address-family" : [
                {
                    "address-family-name" : [
                    {
                        "data" : "inet"
                    }
                    ],
                    "mtu" : [
                    {
                        "data" : "Unlimited"
                    }
                    ],
                    "max-local-cache" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "new-hold-limit" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-curr-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-unresolved-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-dropcnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "address-family-flags" : [
                    {
                        "ifff-sendbcast-pkt-to-re" : [
                        {
                            "data" : [null]
                        }
                        ]
                    }
                    ],
                    "interface-address" : [
                    {
                        "ifa-flags" : [
                        {
                            "ifaf-current-default" : [
                            {
                                "data" : [null]
                            }
                            ],
                            "ifaf-current-primary" : [
                            {
                                "data" : [null]
                            }
                            ]
                        }
                        ],
                        "ifa-local" : [
                        {
                            "data" : "192.168.123.6"
                        }
                        ]
                    }
                    ]
                },
                {
                    "address-family-name" : [
                    {
                        "data" : "inet6"
                    }
                    ],
                    "mtu" : [
                    {
                        "data" : "Unlimited"
                    }
                    ],
                    "max-local-cache" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "new-hold-limit" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-curr-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-unresolved-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-dropcnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "address-family-flags" : [
                    {
                        "ifff-none" : [
                        {
                            "data" : [null]
                        }
                        ]
                    }
                    ],
                    "interface-address" : [
                    {
                        "ifa-flags" : [
                        {
                            "internal-flags" : [
                            {
                                "data" : "0x800"
                            }
                            ]
                        }
                        ],
                        "ifa-local" : [
                        {
                            "data" : "fe80::205:860f:fc71:a000"
                        }
                        ],
                        "interface-address" : [
                        {
                            "in6-addr-flags" : [
                            {
                                "ifaf-none" : [
                                {
                                    "data" : [null]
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
            },
            {
                "name" : [
                {
                    "data" : "lo0.10"
                }
                ],
                "local-index" : [
                {
                    "data" : "553"
                }
                ],
                "snmp-index" : [
                {
                    "data" : "510"
                }
                ],
                "if-config-flags" : [
                {
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ]
                }
                ],
                "encapsulation" : [
                {
                    "data" : "Unspecified"
                }
                ],
                "policer-overhead" : [
                {
                }
                ],
                "traffic-statistics" : [
                {
                    "attributes" : {"junos:style" : "brief"},
                    "input-packets" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "output-packets" : [
                    {
                        "data" : "0"
                    }
                    ]
                }
                ],
                "filter-information" : [
                {
                }
                ],
                "address-family" : [
                {
                    "address-family-name" : [
                    {
                        "data" : "inet"
                    }
                    ],
                    "mtu" : [
                    {
                        "data" : "Unlimited"
                    }
                    ],
                    "max-local-cache" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "new-hold-limit" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-curr-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-unresolved-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-dropcnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "address-family-flags" : [
                    {
                        "ifff-sendbcast-pkt-to-re" : [
                        {
                            "data" : [null]
                        }
                        ]
                    }
                    ],
                    "interface-address" : [
                    {
                        "ifa-flags" : [
                        {
                            "ifaf-current-default" : [
                            {
                                "data" : [null]
                            }
                            ],
                            "ifaf-current-primary" : [
                            {
                                "data" : [null]
                            }
                            ]
                        }
                        ],
                        "ifa-local" : [
                        {
                            "data" : "1.1.6.10"
                        }
                        ]
                    }
                    ]
                }
                ]
            },
            {
                "name" : [
                {
                    "data" : "lo0.20"
                }
                ],
                "local-index" : [
                {
                    "data" : "554"
                }
                ],
                "snmp-index" : [
                {
                    "data" : "511"
                }
                ],
                "if-config-flags" : [
                {
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ]
                }
                ],
                "encapsulation" : [
                {
                    "data" : "Unspecified"
                }
                ],
                "policer-overhead" : [
                {
                }
                ],
                "traffic-statistics" : [
                {
                    "attributes" : {"junos:style" : "brief"},
                    "input-packets" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "output-packets" : [
                    {
                        "data" : "0"
                    }
                    ]
                }
                ],
                "filter-information" : [
                {
                }
                ],
                "address-family" : [
                {
                    "address-family-name" : [
                    {
                        "data" : "inet"
                    }
                    ],
                    "mtu" : [
                    {
                        "data" : "Unlimited"
                    }
                    ],
                    "max-local-cache" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "new-hold-limit" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-curr-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-unresolved-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-dropcnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "address-family-flags" : [
                    {
                        "ifff-sendbcast-pkt-to-re" : [
                        {
                            "data" : [null]
                        }
                        ]
                    }
                    ],
                    "interface-address" : [
                    {
                        "ifa-flags" : [
                        {
                            "ifaf-current-default" : [
                            {
                                "data" : [null]
                            }
                            ],
                            "ifaf-current-primary" : [
                            {
                                "data" : [null]
                            }
                            ]
                        }
                        ],
                        "ifa-local" : [
                        {
                            "data" : "1.1.6.20"
                        }
                        ]
                    }
                    ]
                }
                ]
            },
            {
                "name" : [
                {
                    "data" : "lo0.16385"
                }
                ],
                "local-index" : [
                {
                    "data" : "555"
                }
                ],
                "snmp-index" : [
                {
                    "data" : "22"
                }
                ],
                "if-config-flags" : [
                {
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ]
                }
                ],
                "encapsulation" : [
                {
                    "data" : "Unspecified"
                }
                ],
                "policer-overhead" : [
                {
                }
                ],
                "traffic-statistics" : [
                {
                    "attributes" : {"junos:style" : "brief"},
                    "input-packets" : [
                    {
                        "data" : "2630399"
                    }
                    ],
                    "output-packets" : [
                    {
                        "data" : "2630399"
                    }
                    ]
                }
                ],
                "filter-information" : [
                {
                }
                ],
                "address-family" : [
                {
                    "address-family-name" : [
                    {
                        "data" : "inet"
                    }
                    ],
                    "mtu" : [
                    {
                        "data" : "Unlimited"
                    }
                    ],
                    "max-local-cache" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "new-hold-limit" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-curr-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-unresolved-cnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "intf-dropcnt" : [
                    {
                        "data" : "0"
                    }
                    ],
                    "address-family-flags" : [
                    {
                        "ifff-none" : [
                        {
                            "data" : [null]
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

{master:0}
    """

    interfaces = parse_show_interfaces_json(text)
    assert interfaces == [
        JunosInterface(
            name="lo0",
            state=JunosInterfaceState(admin=True, line=True),
            speed=None,
            bandwidth=None,
            mtu="Unlimited",
            interface_type="Physical interface",
        ),
        JunosInterface(
            name="lo0.0",
            state=JunosInterfaceState(admin=True, line=True),
            speed=None,
            bandwidth=None,
            mtu="Unlimited",
            interface_type="Logical interface",
        ),
        JunosInterface(
            name="lo0.10",
            state=JunosInterfaceState(admin=True, line=True),
            speed=None,
            bandwidth=None,
            mtu="Unlimited",
            interface_type="Logical interface",
        ),
        JunosInterface(
            name="lo0.20",
            state=JunosInterfaceState(admin=True, line=True),
            speed=None,
            bandwidth=None,
            mtu="Unlimited",
            interface_type="Logical interface",
        ),
        JunosInterface(
            name="lo0.16385",
            state=JunosInterfaceState(admin=True, line=True),
            speed=None,
            bandwidth=None,
            mtu="Unlimited",
            interface_type="Logical interface",
        ),
    ]


def test_parse_show_interfaces_json_admin_up_line_down() -> None:
    """
    Testing ony physical interface parsing
    """

    text = """
    {
    "interface-information" : [
    {
        "attributes" : {"xmlns" : "http://xml.juniper.net/junos/17.4R1/junos-interface",
                        "junos:style" : "normal"
                       },
        "physical-interface" : [
        {
            "name" : [
            {
                "data" : "gr-0/0/0"
            }
            ],
            "admin-status" : [
            {
                "data" : "up",
                "attributes" : {"junos:format" : "Enabled"}
            }
            ],
            "oper-status" : [
            {
                "data" : "down"
            }
            ],
            "local-index" : [
            {
                "data" : "645"
            }
            ],
            "snmp-index" : [
            {
                "data" : "504"
            }
            ],
            "if-type" : [
            {
                "data" : "GRE"
            }
            ],
            "link-level-type" : [
            {
                "data" : "GRE"
            }
            ],
            "mtu" : [
            {
                "data" : "Unlimited"
            }
            ],
            "speed" : [
            {
                "data" : "800mbps"
            }
            ],
            "if-device-flags" : [
            {
                "ifdf-present" : [
                {
                    "data" : [null]
                }
                ],
                "ifdf-running" : [
                {
                    "data" : [null]
                }
                ]
            }
            ],
            "ifd-specific-config-flags" : [
            {
            }
            ],
            "if-config-flags" : [
            {
                "iff-point-to-point" : [
                {
                    "data" : [null]
                }
                ],
                "iff-snmp-traps" : [
                {
                    "data" : [null]
                }
                ]
            }
            ],
            "traffic-statistics" : [
            {
                "attributes" : {"junos:style" : "brief"},
                "input-bps" : [
                {
                    "data" : "0"
                }
                ],
                "input-pps" : [
                {
                    "data" : "0"
                }
                ],
                "output-bps" : [
                {
                    "data" : "0"
                }
                ],
                "output-pps" : [
                {
                    "data" : "0"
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

    interfaces = parse_show_interfaces_json(text)
    assert interfaces == [
        JunosInterface(
            name="gr-0/0/0",
            state=JunosInterfaceState(admin=True, line=False),
            speed=_to_bandwidth("800mbps"),
            bandwidth=None,
            mtu="Unlimited",
            interface_type="Physical interface",
        )
    ]


def test_get_admin_logical() -> None:
    """
    Testing logical admin and line with value "iff-up"
    """

    text = """
    {
                "if-config-flags" : [
                {
                    "iff-up" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "internal-flags" : [
                    {
                        "data" : "0x4004000"
                    }
                    ]
                }
                ]
    }
    """
    admin_physical = False
    line_physical = True
    text = json.loads(text)
    text = text["if-config-flags"][0]
    assert _get_admin_logical(text, admin_physical, line_physical) == (True, True)

    """
    Testing logical admin and line with value "iff-down"
    """

    text = """
    {
                "if-config-flags" : [
                {
                    "iff-down" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "internal-flags" : [
                    {
                        "data" : "0x4004000"
                    }
                    ]
                }
                ]
    }
    """
    admin_physical = False
    line_physical = True
    text = json.loads(text)
    text = text["if-config-flags"][0]
    assert _get_admin_logical(text, admin_physical, line_physical) == (False, False)

    """
    Testing logical admin and line with value "iff-hardware-down" (e.g., IRB with no bridge members)
    """

    text = """
    {
                "if-config-flags" : [
                {
                    "iff-up" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "iff-hardware-down" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ]
                }
                ]
    }
    """
    admin_physical = True
    line_physical = True
    text = json.loads(text)
    text = text["if-config-flags"][0]
    assert _get_admin_logical(text, admin_physical, line_physical) == (True, False)

    """
    Testing logical admin and line with value "iff-device-down" (parent physical interface down)
    """

    text = """
    {
                "if-config-flags" : [
                {
                    "iff-device-down" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ]
                }
                ]
    }
    """
    admin_physical = True
    line_physical = False
    text = json.loads(text)
    text = text["if-config-flags"][0]
    assert _get_admin_logical(text, admin_physical, line_physical) == (True, False)

    """
    Testing logical admin and line being inherited from physical
    """

    text = """
    {
                "if-config-flags" : [
                {
                    "iff-snmp-traps" : [
                    {
                        "data" : [null]
                    }
                    ],
                    "internal-flags" : [
                    {
                        "data" : "0x4004000"
                    }
                    ]
                }
                ]
    }
    """
    admin_physical = False
    line_physical = True
    text = json.loads(text)
    text = text["if-config-flags"][0]
    assert _get_admin_logical(text, admin_physical, line_physical) == (False, True)


def test_to_bandwidth() -> None:
    assert _to_bandwidth("") is None
    assert _to_bandwidth("1kbps") == 1000
    assert _to_bandwidth("1mbps") == 1000000
    assert _to_bandwidth("1gbps") == 1000000000
    assert _to_bandwidth(None) is None
    assert _to_bandwidth("1KBPS") == 1000


@pytest.mark.parametrize(
    "addresses,addressless",
    [
        ([], True),
        (["fe80::205:860f:fc71:6f00"], True),
        (["1.1.1.1", "fe80::205:860f:fc71:3200"], False),
    ],
)
def test_parse_show_interfaces_json_addressless(
    addresses: list[str], addressless: bool
) -> None:
    unit = {
        "name": [{"data": "lo0.0"}],
        "if-config-flags": [{}],
        "address-family": [
            {"interface-address": [{"ifa-local": [{"data": a}]} for a in addresses]}
        ],
    }
    physical = {
        "name": [{"data": "lo0"}],
        "admin-status": [{"data": "up"}],
        "oper-status": [{"data": "up"}],
        "logical-interface": [unit],
    }
    text = json.dumps({"interface-information": [{"physical-interface": [physical]}]})
    parsed = parse_show_interfaces_json(text)
    assert [i.addressless for i in parsed] == [False, addressless]


@pytest.mark.parametrize(
    "family,lag_member",
    [
        (
            {
                "address-family-name": [{"data": "aenet"}],
                "ae-bundle-name": [{"data": "ae0.0"}],
            },
            True,
        ),
        ({"address-family-name": [{"data": "inet"}]}, False),
    ],
)
def test_parse_show_interfaces_json_lag_member(family: dict, lag_member: bool) -> None:
    unit = {
        "name": [{"data": "ge-0/0/0.0"}],
        "if-config-flags": [{}],
        "address-family": [family],
    }
    physical = {
        "name": [{"data": "ge-0/0/0"}],
        "admin-status": [{"data": "up"}],
        "oper-status": [{"data": "up"}],
        "logical-interface": [unit],
    }
    text = json.dumps({"interface-information": [{"physical-interface": [physical]}]})
    parsed = parse_show_interfaces_json(text)
    assert [i.lag_member for i in parsed] == [False, lag_member]


def test_parse_show_interfaces_json_description() -> None:
    text = json.dumps(
        {
            "interface-information": [
                {
                    "physical-interface": [
                        {
                            "name": [{"data": "ge-0/0/4"}],
                            "admin-status": [{"data": "up"}],
                            "oper-status": [{"data": "up"}],
                            "description": [{"data": "from-range"}],
                            "logical-interface": [
                                {
                                    "name": [{"data": "ge-0/0/4.0"}],
                                    "if-config-flags": [{"iff-up": [{"data": ""}]}],
                                    "description": [{"data": "unit-desc"}],
                                }
                            ],
                        },
                        {
                            "name": [{"data": "ge-0/0/5"}],
                            "admin-status": [{"data": "up"}],
                            "oper-status": [{"data": "down"}],
                        },
                    ]
                }
            ]
        }
    )
    parsed = {i.name: i.description for i in parse_show_interfaces_json(text)}
    assert parsed == {
        "ge-0/0/4": "from-range",
        "ge-0/0/4.0": "unit-desc",
        "ge-0/0/5": None,
    }


@pytest.mark.parametrize(
    "data, description",
    [
        # Each byte of the UTF-8 encoding is a reference of its own.
        (
            "caf&#195;&#169; &#226;&#128;&#148; &#230;&#157;&#177;&#228;&#186;&#172;",
            "café — 東京",
        ),
        # A lone lead byte, which Junos stores when it rejects the character.
        ("&#226;", "\\xe2"),
        ("caf", "caf"),
    ],
)
def test_parse_show_interfaces_json_description_byte_references(
    data: str, description: str
) -> None:
    text = json.dumps(
        {
            "interface-information": [
                {
                    "physical-interface": [
                        {
                            "name": [{"data": "ge-0/0/1"}],
                            "admin-status": [{"data": "up"}],
                            "oper-status": [{"data": "up"}],
                            "description": [{"data": data}],
                        }
                    ]
                }
            ]
        }
    )
    [parsed] = parse_show_interfaces_json(text)
    assert parsed.description == description


def test_parse_show_interfaces_json_snmp_traps() -> None:
    # As vJunos-router prints them: the SNMP-Traps flag is on each port and
    # unit that has no `no-traps`.
    traps = {"iff-snmp-traps": [{"data": [None]}]}
    text = json.dumps(
        {
            "interface-information": [
                {
                    "physical-interface": [
                        {
                            "name": [{"data": "ge-0/0/0"}],
                            "admin-status": [{"data": "up"}],
                            "oper-status": [{"data": "up"}],
                            "if-config-flags": [{}],
                            "logical-interface": [
                                {
                                    "name": [{"data": "ge-0/0/0.0"}],
                                    "if-config-flags": [
                                        {"iff-up": [{"data": [None]}], **traps}
                                    ],
                                }
                            ],
                        },
                        {
                            "name": [{"data": "ge-0/0/1"}],
                            "admin-status": [{"data": "up"}],
                            "oper-status": [{"data": "up"}],
                            "if-config-flags": [traps],
                            "logical-interface": [
                                {
                                    "name": [{"data": "ge-0/0/1.0"}],
                                    "if-config-flags": [{"iff-up": [{"data": [None]}]}],
                                }
                            ],
                        },
                        {
                            "name": [{"data": "ge-0/0/2"}],
                            "admin-status": [{"data": "up"}],
                            "oper-status": [{"data": "up"}],
                        },
                    ]
                }
            ]
        }
    )
    parsed = {i.name: i.snmp_traps for i in parse_show_interfaces_json(text)}
    assert parsed == {
        "ge-0/0/0": False,
        "ge-0/0/0.0": True,
        "ge-0/0/1": True,
        "ge-0/0/1.0": False,
        "ge-0/0/2": None,
    }


def test_inet_mtu() -> None:
    """The protocol MTU of family inet, wherever it is among the families."""

    def family(name: str, mtu: str) -> dict:
        return {
            "address-family-name": [{"data": name}],
            "mtu": [{"data": mtu}],
        }

    assert (
        _inet_mtu({"address-family": [family("inet6", "9178"), family("inet", "9000")]})
        == 9000
    )
    assert _inet_mtu({"address-family": [family("inet6", "9178")]}) is None
    assert _inet_mtu({"address-family": [family("inet", "Unlimited")]}) is None
    assert _inet_mtu({}) is None


def test_switchport_mode() -> None:
    """The mode of each logical unit, from its families and their flags."""

    def unit(name: str, family: str, encapsulation: str, *flags: str) -> dict:
        address_family: dict = {"address-family-name": [{"data": family}]}
        if flags:
            address_family["address-family-flags"] = [
                {flag: [{"data": [None]}] for flag in flags}
            ]
        return {
            "name": [{"data": name}],
            "if-config-flags": [{"iff-up": [{"data": [None]}]}],
            "encapsulation": [{"data": encapsulation}],
            "address-family": [address_family],
        }

    text = json.dumps(
        {
            "interface-information": [
                {
                    "physical-interface": [
                        {
                            "name": [{"data": "ge-0/0/0"}],
                            "admin-status": [{"data": "up"}],
                            "oper-status": [{"data": "up"}],
                            "logical-interface": [
                                unit(
                                    "ge-0/0/0.0",
                                    "bridge",
                                    "Ethernet-Bridge",
                                    "ifff-port-mode-trunk",
                                ),
                                unit("ge-0/0/0.1", "bridge", "Ethernet-Bridge"),
                                unit(
                                    "ge-0/0/0.2",
                                    "eth-switch",
                                    "Ethernet-Bridge",
                                    "ifff-is-primary",
                                    "ifff-port-mode-trunk",
                                ),
                                unit("ge-0/0/0.3", "eth-switch", "Ethernet-Bridge"),
                                unit("ge-0/0/0.4", "inet", "ENET2"),
                                unit("ge-0/0/0.5", "bridge", "VLAN-Bridge"),
                            ],
                        }
                    ]
                }
            ]
        }
    )
    parsed = {i.name: i.switchport_mode for i in parse_show_interfaces_json(text)}
    assert parsed == {
        "ge-0/0/0": None,
        "ge-0/0/0.0": "TRUNK",
        "ge-0/0/0.1": "ACCESS",
        "ge-0/0/0.2": "TRUNK",
        "ge-0/0/0.3": "ACCESS",
        "ge-0/0/0.4": "NONE",
        "ge-0/0/0.5": None,
    }
