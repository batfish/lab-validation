"""Tests for Cisco ASA validation checks.

Fixtures are ASAv 9.5(2)204 output captured under containerlab.
"""

from __future__ import annotations

from typing import Any

from lab_builder import validate
from lab_builder.config import CISCO_ASAV
from lab_builder.models import NodeInfo

PACKET_TRACER_ALLOW = """\

Phase: 1
Type: ROUTE-LOOKUP
Subtype: Resolve Egress Interface
Result: ALLOW
Config:
Additional Information:
found next-hop 10.11.11.1 using egress ifc  outside

Phase: 2
Type: ACCESS-LIST
Subtype: log
Result: ALLOW
Config:
access-group ACL-IN in interface inside
access-list ACL-IN extended permit tcp host 10.10.10.1 host 10.11.11.1 object-group OGS-TEST-TCP
object-group service OGS-TEST-TCP tcp
 port-object eq https
Additional Information:

Phase: 3
Type: FLOW-CREATION
Subtype:
Result: ALLOW
Config:
Additional Information:
New flow created with id 10, packet dispatched to next module

Result:
input-interface: inside
input-status: up
input-line-status: up
output-interface: outside
output-status: up
output-line-status: up
Action: allow
"""

PACKET_TRACER_DROP = """\

Phase: 1
Type: ROUTE-LOOKUP
Subtype: Resolve Egress Interface
Result: ALLOW
Config:
Additional Information:
found next-hop 10.11.11.1 using egress ifc  outside

Phase: 2
Type: ACCESS-LIST
Subtype:
Result: DROP
Config:
Implicit Rule
Additional Information:

Result:
input-interface: inside
input-status: up
input-line-status: up
output-interface: outside
output-status: up
output-line-status: up
Action: drop
Drop-reason: (acl-drop) Flow is denied by configured rule
"""

SHOW_INTERFACE = """\
Interface GigabitEthernet0/0 "inside", is up, line protocol is up
  Hardware is net_vmxnet3, BW 10000 Mbps, DLY 10 usec
"""

SHOW_ROUTE = """\
Routing entry for 10.10.10.0 255.255.255.0
  Known via "connected", distance 0, metric 0 (connected, via interface)
"""

COMMAND = "packet-tracer input inside tcp 10.10.10.1 40000 10.11.11.1 443"
RULE = (
    "access-list ACL-IN extended permit tcp host 10.10.10.1 host 10.11.11.1 "
    "object-group OGS-TEST-TCP"
)


def _node(output_by_command: dict[str, str], monkeypatch) -> NodeInfo:
    def fake_run(node: NodeInfo, command: str, timeout: int = 60) -> str:
        return output_by_command[command]

    monkeypatch.setattr(validate, "run_command", fake_run)
    return NodeInfo(
        name="asa1",
        kind=CISCO_ASAV.containerlab_kind,
        profile=CISCO_ASAV,
        management_ip="172.20.20.2",
    )


def _spec(**overrides: Any) -> dict[str, Any]:
    spec = {
        "type": "packet_tracer",
        "node": "asa1",
        "interface": "inside",
        "protocol": "tcp",
        "source": "10.10.10.1",
        "source_port": 40000,
        "destination": "10.11.11.1",
        "destination_port": 443,
        "action": "allow",
    }
    spec.update(overrides)
    return spec


def test_parse_packet_tracer() -> None:
    action, phases = validate.parse_asa_packet_tracer(PACKET_TRACER_ALLOW)
    assert action == "allow"
    assert [(p.type, p.result) for p in phases] == [
        ("ROUTE-LOOKUP", "ALLOW"),
        ("ACCESS-LIST", "ALLOW"),
        ("FLOW-CREATION", "ALLOW"),
    ]
    assert phases[1].config == [
        "access-group ACL-IN in interface inside",
        RULE,
        "object-group service OGS-TEST-TCP tcp",
        "port-object eq https",
    ]
    assert validate.parse_asa_packet_tracer(PACKET_TRACER_DROP)[0] == "drop"
    assert validate.parse_asa_packet_tracer("") == ("", [])


def test_packet_tracer_check(monkeypatch) -> None:
    node = _node({COMMAND: PACKET_TRACER_ALLOW}, monkeypatch)
    (result,) = validate.run_checks([node], [_spec(rule=RULE)])
    assert result.passed, result.detail
    (result,) = validate.run_checks([node], [_spec(action="drop")])
    assert not result.passed
    (result,) = validate.run_checks([node], [_spec(rule="Implicit Rule")])
    assert not result.passed

    node = _node({COMMAND: PACKET_TRACER_DROP}, monkeypatch)
    (result,) = validate.run_checks(
        [node], [_spec(action="drop", rule="Implicit Rule")]
    )
    assert result.passed, result.detail


def test_interface_and_route_checks(monkeypatch) -> None:
    node = _node(
        {
            "show interface GigabitEthernet0/0": SHOW_INTERFACE,
            "show interface GigabitEthernet0/1": SHOW_INTERFACE.replace(
                'GigabitEthernet0/0 "inside", is up',
                'GigabitEthernet0/1 "outside", is down',
            ),
            "show route 10.10.10.0 255.255.255.0": SHOW_ROUTE,
            "show route 10.11.11.0 255.255.255.0": "% Network not in table",
        },
        monkeypatch,
    )
    checks = [
        {"type": "interface_up", "node": "asa1", "interface": "GigabitEthernet0/0"},
        {"type": "interface_up", "node": "asa1", "interface": "GigabitEthernet0/1"},
        {
            "type": "route_exists",
            "node": "asa1",
            "table": "default",
            "prefix": "10.10.10.0/24",
        },
        {
            "type": "route_exists",
            "node": "asa1",
            "table": "default",
            "prefix": "10.11.11.0/24",
        },
    ]
    assert [r.passed for r in validate.run_checks([node], checks)] == [
        True,
        False,
        True,
        False,
    ]


def test_packet_tracer_check_icmp(monkeypatch) -> None:
    command = "packet-tracer input inside icmp 10.10.10.1 8 0 10.11.11.1"
    node = _node({command: PACKET_TRACER_DROP}, monkeypatch)
    spec = _spec(protocol="icmp", icmp_type=8, icmp_code=0, action="drop")
    del spec["source_port"], spec["destination_port"]
    (result,) = validate.run_checks([node], [spec])
    assert result.passed, result.detail
    assert result.detail == f"{command}: drop"
