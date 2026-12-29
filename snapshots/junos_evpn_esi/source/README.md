# junos_evpn_esi

What Junos does with an Ethernet segment identifier (ESI) configured on an
aggregated Ethernet interface (`set interfaces ae0 esi <10-byte ESI>` and
`set interfaces ae0 esi all-active`).

## Topology

```
pe1 (AS 65000) --- ge-0/0/0 <-> ge-0/0/0 --- pe2 (AS 65000)
  lo0 10.255.0.1/32    core 10.0.12.0/31     lo0 10.255.0.2/32
  ge-0/0/1 in ae0                            ge-0/0/1 in ae0
        \                                      /
         ge-0/0/0 ------ ce1 ae0 ------ ge-0/0/1
```

All three nodes are vJunos-router. pe1 and pe2 run iBGP between their
loopbacks with `family evpn signaling`, MPLS and LDP on the core link, and
an EVPN instance `EVPN100` (`instance-type evpn`, VLAN 100) on `ae0.100`.
Each PE's `ae0` has one member link to ce1 and is configured with

```
set interfaces ae0 esi 00:11:22:33:44:55:66:77:88:99
set interfaces ae0 esi all-active
set interfaces ae0 aggregated-ether-options lacp system-id 00:00:00:00:00:99
set interfaces ae0 aggregated-ether-options lacp admin-key 1
```

so both PEs present one LACP partner to ce1, and ce1 bundles its two links
into a single `ae0`, multihomed all-active to the two PEs.

## What the device does

- `show interfaces | display json` reports `esi-value`
  `00:11:22:33:44:55:66:77:88:99` and `esi-mode` `all-active` for `ae0` on
  both PEs.
- Each PE originates, for that ESI, an Ethernet segment route (type 4), a
  per-ES Ethernet A-D route (type 1, Ethernet tag `FFFF:FFFF`) and a per-EVI
  Ethernet A-D route (type 1, RD `<lo0>:100`), and receives the other PE's.
  In the collected `show route | display json` they are in `bgp.evpn.0`,
  for example on pe1:

  ```
  1:10.255.0.2:0::112233445566778899::FFFF:FFFF   (BGP, from pe2)
  1:10.255.0.2:100::112233445566778899::0         (BGP, from pe2)
  4:10.255.0.2:0::112233445566778899:10.255.0.2   (BGP, from pe2)
  ```

  with the same three from pe1 originated locally (protocol EVPN). Junos
  prints the ESI in hex without its leading zeros: `112233445566778899` is
  `00:11:22:33:44:55:66:77:88:99`.

- The PEs elect pe1 (10.255.0.1) designated forwarder for the segment
  (`show evpn instance EVPN100 extensive`, not collected).

The lab gave the same routes, ESI and designated forwarder across fresh
deployments, a BGP session clear, and flaps of each PE's ae0 member link.

## What it tests

- `test_recognized_lines` (from `validation/parse_warnings.yaml`): Batfish
  must not report the two `esi` lines as unrecognized syntax.
- `test_evpn_rib_routes`: each type 1 and type 4 route in the device's
  `bgp.evpn.0` must be in Batfish's EVPN RIB for the node. Batfish models no
  EVPN route of either type, so this test fails on pe1 and pe2 and is an
  expected failure for batfish/batfish#6303. Batfish also does not recognize
  the `instance-type evpn` routing instance the routes belong to
  (batfish/batfish#10778).

The type 2 (MAC/IP) and type 3 (inclusive multicast) routes the PEs also
exchange are not compared: the Junos EVPN route parser reads only types 1,
4 and 5 from `bgp.evpn.0`.

`checks.yaml` checks the three `ae0` bundles and the iBGP session. It does
not check the type 1 and type 4 routes: its `route_exists` check passes the
prefix to `show route table <table> <prefix> exact`, which Junos does not
accept for an EVPN NLRI. They are present within seconds of the session
coming up. No session in the lab stays down by design.
