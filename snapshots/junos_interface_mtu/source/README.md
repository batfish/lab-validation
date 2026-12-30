# junos_interface_mtu

What vJunos-router 25.4R1.12 does with `mtu` on a physical Ethernet port:
the port takes it as its media MTU, which counts the 14-byte Ethernet
header, and each family on the port's units gets a protocol MTU 14 bytes
smaller, unless the family sets its own `mtu`. Batfish gives the unit the
port's `mtu` itself (batfish/batfish#3437).

    r1 ge-0/0/0 -- r2 ge-0/0/0
    r1 ge-0/0/1 -- r2 ge-0/0/1
    r1 ge-0/0/2 -- r2 ge-0/0/2
    r1 ge-0/0/3 -- r2 ge-0/0/3

| r1 port  | MTU config                                     | Port MTU | unit 0 inet / inet6 MTU |
| -------- | ---------------------------------------------- | -------- | ----------------------- |
| ge-0/0/0 | `mtu 9192` from group `CLUSTER-SW-PORT <*>`    | 9192     | 9178 / 9178             |
| ge-0/0/1 | `mtu 9192` on the port                         | 9192     | 9178 / 9178             |
| ge-0/0/2 | none (control)                                 | 1514     | 1500 / 1500             |
| ge-0/0/3 | `mtu 9192` on the port, `family inet mtu 9000` | 9192     | 9000 / (no inet6)       |

ge-0/0/0 inherits its `mtu` from a wildcard group through `apply-groups`,
as in the issue; ge-0/0/1 sets it directly. The device gives both the
same MTUs, so the group plays no part in the gap. The issue's group also
held `disable`, which is left out here: it was split into its own issue
(batfish/batfish#3442). With it, the device keeps a `Local` route with
next hop `Reject` for the disabled port's address, which this lab's main
RIB test does not expect, so the main RIB test would fail for a reason
other than MTU.

r2 has no MTU configuration and its ports are the far ends of r1's, so
that r1's ports are up. No routing session runs in this lab;
`checks.yaml` checks that all eight ports' units are up.

What to read: `show/r1/show_interfaces_|_display_json.txt`, the `mtu` of
each `physical-interface` (the port MTU) and the `mtu` of each
`address-family` of its `logical-interface` (the protocol MTU). The lab's
`test_interface_properties` compares the inet protocol MTU of each unit
with Batfish's `MTU` of the same unit.

The value a family takes is not shown here for a port with
`vlan-tagging`, whose header is 4 bytes longer.

## Build

Built with `lab_builder` (see `infra/README.md`).
