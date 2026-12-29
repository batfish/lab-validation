# junos_interface_range_switching

What vJunos-router 25.4R1.12 does with the switching settings of an
`interfaces interface-range`: the member ports get them. That holds both
when they are written in the range and when they come from a group named
by `apply-groups` in the range (batfish/batfish#5869).

    r1 ge-0/0/0 -- r2 ge-0/0/0   VLAN 10
    r1 ge-0/0/1 -- r2 ge-0/0/1   VLAN 20
    r1 ge-0/0/2 -- r2 ge-0/0/2   VLAN 30

| r1 port  | Where r1's `unit 0 family bridge { interface-mode access; vlan-id N; }` comes from                                              |
| -------- | ------------------------------------------------------------------------------------------------------------------------------- |
| ge-0/0/0 | `interface-range ACCESS_V10` (VLAN 10)                                                                                          |
| ge-0/0/1 | group `ACCESS_V20` (`interfaces <*> unit 0 ...`, VLAN 20), applied by `apply-groups ACCESS_V20` in `interface-range ACCESS_V20` |
| ge-0/0/2 | the port itself (VLAN 30, control)                                                                                              |

Each link is an access port in its own bridge domain (`BD10`, `BD20`,
`BD30`) on both routers, with an IRB in that domain on each router, and
each pair of IRBs runs an eBGP session (r1 AS 65001, r2 AS 65002). r2
configures every access port on the port itself. r2 advertises one prefix over
each session: 192.0.2.10/32 to 10.0.10.1, 192.0.2.20/32 to 10.0.20.1 and
192.0.2.30/32 to 10.0.30.1. A session comes up only if r1's port on that
link is in the right VLAN, so r1's route to each prefix
shows whether its port took the settings.

On the device all three ports are in their bridge domains (`show bridge
domain` lists ge-0/0/0.0 in BD10, ge-0/0/1.0 in BD20, ge-0/0/2.0 in BD30),
all three sessions are Established, and r1 has each prefix by BGP with
the next hop of its VLAN.

The issue is about EX switches, which use `family ethernet-switching`
and a `vlans` stanza. vJunos-router ignores the `vlans` stanza
("configuration block ignored: unsupported platform"), so this lab uses
the MX form, `family bridge` and `bridge-domains`. The interface-range
and `apply-groups` statements are the same on both.

Batfish already copies `unit 0 family ethernet-switching` from a range to
its members (batfish/batfish#10321), so this lab does not test that form.
What it shows Batfish missing is `unit 0 family bridge` in a range
(VLAN 10) and `apply-groups` in a range (VLAN 20).

The ports are access ports rather than trunks (as in the issue) because
Batfish does not yet use `family bridge vlan-id-list`, the trunk form on
this platform, so a trunk would leave the control without its VLAN in
Batfish too.

`checks.yaml` checks that the three sessions are Established and that r1
has each prefix with the next hop of its VLAN. No session stays down by
design.

What to read: `show/r1/show_route_|_display_json.txt` (192.0.2.10/32,
192.0.2.20/32 and 192.0.2.30/32, each via BGP) and
`show/r1/show_bgp_neighbor_|_display_json.txt`.

## Build

Built with `lab_builder` (see `infra/README.md`).
