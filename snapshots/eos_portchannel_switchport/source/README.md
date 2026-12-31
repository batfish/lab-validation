# eos_portchannel_switchport

What Arista cEOS 4.36.0.1F reports and does for the members of an LACP
port-channel that is an 802.1Q trunk, when the members carry no switchport
commands of their own. The lab is for batfish/batfish#9045, which asks
whether the members should be reported as TRUNK, like their port-channel.

r1 and r2 are joined by two links, Ethernet1 and Ethernet2 on each side,
both in `channel-group 1 mode active`. `Port-Channel1` is
`switchport mode trunk` with `switchport trunk allowed vlan 10,20`. Each
switch has SVIs Vlan10 and Vlan20 and runs one eBGP session over each, so
both VLANs must cross the trunk, and advertises its Loopback0. Each also has
an SVI Vlan1, which no port carries.

What the devices show:

- `show interfaces switchport | json` lists Ethernet1 and Ethernet2 with
  `mode: access` (access VLAN 1, their own default settings) and
  Port-Channel1 with `mode: trunk`. EOS does not report the members as
  trunks.
- `show interfaces | json` gives the members `forwardingModel: dataLink`
  and `interfaceMembership: Member of Port-Channel1`: they do not bridge on
  their own. No port is in VLAN 1, so Vlan1 is `lowerLayerDown` and its
  10.0.1.0/24 is not in the routing table.

Batfish reports the members as ACCESS, which matches the device, and
`test_interface_properties` compares that mode. Batfish counts
Port-Channel1's native VLAN 1, which the trunk does not allow, so it
keeps Vlan1 up and has a connected 10.0.1.0/24 that the devices do not
(batfish/lab-validation#806): `test_main_rib_routes` fails on both nodes
(see `validation/sickbay.yaml`).

`checks.yaml` verifies that Port-Channel1 and its members are up on both
switches, that all four eBGP sessions are established and that each switch
has the other's loopback. Vlan1 is down by design and has no check.

## Build

Built with `lab_builder` on an EC2 host (see `infra/README.md`).
