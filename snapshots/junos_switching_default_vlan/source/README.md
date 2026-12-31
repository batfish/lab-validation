# junos_switching_default_vlan

What vJunos-switch 25.4R1.12 does with a port that has `family
ethernet-switching` and no `vlan members` (batfish/batfish#10913).

    r1 ge-0/0/0 -- sw1 ge-0/0/0   ethernet-switching, no vlan members
    r2 ge-0/0/0 -- sw1 ge-0/0/1   ethernet-switching, no vlan members
    r1 ge-0/0/1 -- sw1 ge-0/0/2   vlan members v10 (control)
    r2 ge-0/0/1 -- sw1 ge-0/0/3   vlan members v10 (control)

sw1 is a vJunos-switch. Its ge-0/0/0 and ge-0/0/1 have `unit 0 family
ethernet-switching` and nothing under it: no `interface-mode` and no
`vlan members`. Its ge-0/0/2 and ge-0/0/3 have `vlan members v10`. The
only VLAN configured is `vlans v10 vlan-id 10`; there is no `vlans
default` stanza.

r1 and r2 are vJunos-routers with an address on each of their ports
(10.1.0.0/24 on ge-0/0/0, 10.10.0.0/24 on ge-0/0/1) and one eBGP session
over each subnet (AS 65001 and AS 65002). They reach each other only
through sw1, so the session over 10.1.0.0/24 comes up only if sw1
bridges its ge-0/0/0 and ge-0/0/1 in one VLAN.

On the device, ge-0/0/0.0 and ge-0/0/1.0 are untagged access ports of
the VLAN `default`, tag 1, in the instance `default-switch` (`show
vlans`, `show ethernet-switching interface`), and both sessions are
Established. A model that gives a port with no `vlan members` no
switchport, or no VLAN, has sw1 bridge nothing on ge-0/0/0 and
ge-0/0/1, so r1 and r2 have no layer-3 adjacency over 10.1.0.0/24 and
that session is down.

`checks.yaml` checks the four sessions and that sw1 lists ge-0/0/0.0 and
ge-0/0/1.0 in VLAN `default` (tag 1) and ge-0/0/2.0 and ge-0/0/3.0 in
v10. It also has sw1's `show vlans` and `show ethernet-switching
interface` collected.
