# junos_rstp_edge

What vJunos-router 25.4R1.12 does with `edge` under `protocols rstp
interface`: it treats the port as an RSTP edge port, which forwards as
soon as it is up instead of waiting through the discarding and learning
states. Batfish parses the statement but does not use it, so it reports
`Spanning_Tree_Portfast` false on every Junos interface
(batfish/batfish#5986).

    r1 ge-0/0/0 -- r2 ge-0/0/0
    r1 ge-0/0/1 -- r2 ge-0/0/1
    r1 ge-0/0/2 -- r2 ge-0/0/2

| r1 port  | RSTP config               | On the device              |
| -------- | ------------------------- | -------------------------- |
| ge-0/0/0 | `interface ge-0/0/0 edge` | edge (`Pt-Pt/EDGE`)        |
| ge-0/0/1 | `interface ge-0/0/1 edge` | edge (`Pt-Pt/EDGE`)        |
| ge-0/0/2 | `interface ge-0/0/2`      | not edge (`Pt-Pt/NONEDGE`) |

r1 bridges its three ports in bridge domain `BD10` (`family bridge`,
access, VLAN 10) and runs RSTP on all three. ge-0/0/2 is the control: it
runs RSTP without `edge`. r2 ge-0/0/2 is non-edge too
(`show/r2/show_spanning-tree_interface_detail_|_display_json.txt`).

Junos reports edge status as it operates. A port configured `edge` that
receives a BPDU stops being an edge port, and a port that is not
configured `edge` becomes one if it hears no BPDU after its link comes
up (within half a minute here; a BPDU then makes it non-edge again). No statement under `protocols rstp` or its `interface` turns the
second off, so each port's neighbor decides what it reports:

- r2 routes on ge-0/0/0 and ge-0/0/1 (`family inet`) and sends no BPDU
  on them, so r1's two `edge` ports stay edge.
- r2 bridges ge-0/0/2 and runs RSTP there, with `bridge-priority 4k` so
  that it is the root bridge whatever the MAC addresses. Its BPDUs keep
  r1 ge-0/0/2 non-edge. Without them, r1 reported ge-0/0/2 `EDGE`
  less than half a minute after its link came up.

The issue is about EX switches, which use `family ethernet-switching`
and a `vlans` stanza. vJunos-router ignores the `vlans` stanza
("configuration block ignored: unsupported platform"), and RSTP then
reports those ports blocking and disabled. So this lab uses the MX form,
`family bridge` and `bridge-domains`. The `protocols rstp interface
... edge` statement is the same on both.

No routing session runs in this lab. `checks.yaml` checks that r1's
three bridged ports and r2 ge-0/0/2 are up.

What to read: `show/r1/show_spanning-tree_interface_detail_|_display_json.txt`,
where `link-type` of each `stp-interface-entry` ends in `EDGE` or
`NONEDGE`. The lab's test compares that with Batfish's
`Spanning_Tree_Portfast` of the same interface.

## Build

Built with `lab_builder` (see `infra/README.md`).
