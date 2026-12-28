import json

from lab_validation.parsers.junos.commands.spanning_tree import (
    parse_show_spanning_tree_interface_detail_json,
)


def _entry(name: str, link_type: str) -> dict:
    return {
        "interface-name": [{"data": name}],
        "port-state": [{"data": "Forwarding"}],
        "port-role": [{"data": "Designated"}],
        "link-type": [{"data": link_type}],
    }


def _output(*entries: dict) -> str:
    return json.dumps(
        {
            "stp-interface-information": [
                {
                    "stp-instance": [
                        {
                            "instance-id": [{"data": "0"}],
                            "stp-interfaces": [
                                {"stp-interface-entry": list(entries)}
                            ],
                        }
                    ]
                }
            ]
        }
    )


def test_parse_edge_and_nonedge() -> None:
    text = _output(
        _entry("ge-0/0/0", "Pt-Pt/EDGE"),
        _entry("ge-0/0/1", "Pt-Pt/NONEDGE"),
        _entry("ge-0/0/2", "Shared/EDGE"),
    )
    assert parse_show_spanning_tree_interface_detail_json(text) == {
        "ge-0/0/0": True,
        "ge-0/0/1": False,
        "ge-0/0/2": True,
    }


def test_parse_master_suffix() -> None:
    text = _output(_entry("ge-0/0/0", "Pt-Pt/EDGE")) + "\n\n{master:0}\n"
    assert parse_show_spanning_tree_interface_detail_json(text) == {"ge-0/0/0": True}


def test_parse_stp_not_running() -> None:
    # What vJunos-router 25.4 prints with no spanning-tree protocol configured.
    text = json.dumps(
        {"output": [{"data": "Spanning-tree is not enabled at global level."}]}
    )
    assert parse_show_spanning_tree_interface_detail_json(text) == {}


def test_parse_not_json() -> None:
    assert (
        parse_show_spanning_tree_interface_detail_json("error: syntax error") == {}
    )
