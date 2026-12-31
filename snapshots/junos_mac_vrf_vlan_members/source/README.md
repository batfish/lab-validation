# junos_mac_vrf_vlan_members

What vJunos-switch 25.4R1.12 does with a trunk port's `vlan members
<name>` when the named VLAN is defined in the `mac-vrf` routing instance
that owns the port, and not under the global `[edit vlans]`
(batfish/batfish#10871).

    r1 ge-0/0/0 (unit 900) -- sw1 ge-0/0/0   trunk, vlan members V900  (by name)
    r2 ge-0/0/0 (unit 900) -- sw1 ge-0/0/1   trunk, vlan members 900   (by number, control)

sw1 is a vJunos-switch. Both of its ports are `family ethernet-switching`
trunks and both are interfaces of the instance `MACVRF` (`instance-type
mac-vrf; service-type vlan-aware;`), which defines `vlans V900 vlan-id
900`. sw1 has no global `vlans` stanza. ge-0/0/0 names the VLAN
(`vlan members V900`). ge-0/0/1 gives its number (`vlan members 900`),
the control.

MACVRF also has the EVPN-VXLAN settings a mac-vrf instance is written
with (`protocols evpn encapsulation vxlan`, a route distinguisher, a
vrf-target, `vtep-source-interface lo0.0` and VNI 9900 for V900). There
is no remote VTEP and no BGP on sw1, so VLAN 900 is only bridged
locally. With the mac-vrf instance alone (instance type, service type,
interfaces and `vlans V900 vlan-id 900`) vJunos-switch 25.4R1.12 accepts
the configuration, but its rpd dumps core and restarts every few minutes.

r1 and r2 are vJunos-routers. Each sends VLAN 900 tagged to sw1 on
`ge-0/0/0 unit 900` (10.9.0.1/24 and 10.9.0.2/24), runs eBGP with the other
over it (AS 65001 and AS 65002), and advertises its loopback
(192.0.2.1/32 and 192.0.2.2/32). The two routers reach each other only
through sw1, so the session comes up, and each learns the other's
loopback, only if both of sw1's ports carry VLAN 900.

On the device both ports carry VLAN 900 tagged (`show ethernet-switching
interface` lists V900, tag 900, tagged, on ge-0/0/0.0 and on
ge-0/0/1.0), the session is Established, and each router has the other's
loopback by BGP with the next hop on VLAN 900.

The name of a VLAN of the mac-vrf instance resolves for a port of that
instance just as a number does. A model that resolves `vlan members`
names only against the global `vlans` gives sw1 ge-0/0/0.0 no allowed
VLAN, so r1 and r2 have no layer-3 adjacency, the BGP session is down,
and neither router has the other's loopback.

`checks.yaml` checks the session from both ends, each router's route to
the other's loopback, and that sw1 lists VLAN 900 on both ports. It also
has sw1's `show ethernet-switching interface` and `show vlans` collected.
