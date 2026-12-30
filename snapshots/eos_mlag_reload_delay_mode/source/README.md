# eos_mlag_reload_delay_mode

What Arista EOS does with `reload-delay mode lacp standby` under
`mlag configuration`, for batfish/batfish#10089. The command is valid EOS
syntax. Batfish's grammar has a rule for it, but the rule is not wired
into the `mlag configuration` block, so Batfish reports the line as
unrecognized syntax.

## Topology

```text
  r1 Ethernet1 ---- Ethernet1 r2
  r1 Ethernet2 ---- Ethernet2 r2
     \_ Port-Channel10 (LACP, MLAG peer link) _/

  r1 Vlan4094 10.0.0.1/30  <-- MLAG peering, iBGP -->  r2 Vlan4094 10.0.0.2/30
  r1 Loopback0 1.1.1.1/32                              r2 Loopback0 2.2.2.2/32
```

- r1 and r2 (cEOS 4.36.0.1F) form MLAG domain `mlag1`. Ethernet1 and
  Ethernet2 are LACP members (`channel-group 10 mode active`) of
  Port-Channel10. Port-Channel10 is a trunk limited to VLAN 4094 by
  `switchport trunk group mlagpeer`, and it is the MLAG `peer-link`.
- `local-interface Vlan4094` and `peer-address` the other switch's
  Vlan4094 address make up the MLAG peering. Spanning tree is off on VLAN 4094.
- Each switch has `reload-delay mode lacp standby` under
  `mlag configuration`.
- iBGP (AS 65000) runs between the Vlan4094 addresses, and each switch
  announces its Loopback0.

There are no MLAG member port-channels (`mlag <id>`): the command changes
what happens to such ports during the reload delay after a switch boots,
and this lab is about the device accepting the line, not about the
transient state.

## What the device does

Both switches accept the command and print it back in their running
configs (`configs/r1/show_running-config.txt` and
`configs/r2/show_running-config.txt`, line 57, under
`mlag configuration`). MLAG comes up active, with one switch primary and
the other secondary, and `show mlag detail` (not among the collected
commands) reports `Lacp standby: True` on both. Which switch becomes
primary varies between deployments, and nothing collected depends on it.
Port-Channel10 and Vlan4094 are up on both switches, the iBGP session is
Established, and each switch has the other's Loopback0 in its main RIB.

## What Batfish should show

Batfish should recognize `reload-delay mode lacp standby` on r1 and r2.
`validation/parse_warnings.yaml` lists it under `expects_recognized`, and
`test_recognized_lines` fails while Batfish reports the line as
unrecognized syntax. Interfaces and routes do not depend on the command.
