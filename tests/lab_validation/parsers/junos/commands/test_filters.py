import json

from lab_validation.parsers.junos.commands.filters import (
    JunosAppliedFilter,
    parse_show_interfaces_filters_json,
)


def _d(value: str) -> list[dict[str, str]]:
    return [{"data": value}]


def _output() -> str:
    # The shape of vJunos-router 25.4R1 `show interfaces filters | display json`.
    return json.dumps(
        {
            "interface-filter-information": [
                {
                    "physical-interface": [
                        {"name": _d("cbp0")},
                        {
                            "name": _d("lo0"),
                            "logical-interface": [
                                {
                                    "name": _d("lo0.0"),
                                    "filter-information": [
                                        {},
                                        {
                                            "filter-family": _d("inet"),
                                            "filter-input": _d("V4PROTECT"),
                                        },
                                        {
                                            "filter-family": _d("inet6"),
                                            "filter-input": _d("6PROTECTHOST"),
                                        },
                                    ],
                                },
                                {
                                    "name": _d("lo0.16384"),
                                    "filter-information": [
                                        {},
                                        {"filter-family": _d("inet")},
                                    ],
                                },
                            ],
                        },
                        {
                            "name": _d("ge-0/0/0"),
                            "logical-interface": [
                                {
                                    "name": _d("ge-0/0/0.0"),
                                    "filter-information": [
                                        {},
                                        {
                                            "filter-family": _d("inet6"),
                                            "filter-output": _d("6EGRESS"),
                                        },
                                        {"filter-family": _d("multiservice")},
                                    ],
                                }
                            ],
                        },
                    ]
                }
            ]
        }
    )


def test_parse_show_interfaces_filters_json() -> None:
    assert parse_show_interfaces_filters_json(_output() + "\n{master:0}\n") == [
        JunosAppliedFilter(
            interface="lo0.0", family="inet", direction="filter-input", name="V4PROTECT"
        ),
        JunosAppliedFilter(
            interface="lo0.0",
            family="inet6",
            direction="filter-input",
            name="6PROTECTHOST",
        ),
        JunosAppliedFilter(
            interface="ge-0/0/0.0",
            family="inet6",
            direction="filter-output",
            name="6EGRESS",
        ),
    ]
