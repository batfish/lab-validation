# sros_vprn_sap_interface: a VPRN interface bound by a SAP

Two Nokia SR-SIM routers (SR OS 26.3.R1). It shows that a `service vprn`
interface bound to a port by `sap` (rather than by `port`) is an ordinary
layer-3 interface that exchanges traffic with its neighbor.
batfish/batfish#10709.

```
r1 [VPRN RED "to-r2": sap 1/1/c1/1] ---- [Base "to-r1": port 1/1/c1/1] r2
      10.0.0.0/31, AS 65001                     10.0.0.1/31, AS 65002
      lo-red 172.16.1.1/32                      system 2.2.2.2/32
```

- **r1**: port 1/1/c1/1 is in `ethernet mode access` with `encap-type null`,
  so the SAP is the bare port `1/1/c1/1` (no VLAN tag). VPRN "RED"
  (service-id 30, AS 65001) has interface "to-r2" (10.0.0.0/31) bound by
  `sap 1/1/c1/1`, a loopback "lo-red" (172.16.1.1/32), and an eBGP neighbor
  10.0.0.1 (AS 65002) to which it exports only 172.16.1.1/32.
- **r2**: Base router interface "to-r1" (10.0.0.1/31) on network port
  1/1/c1/1 (null encapsulation), eBGP neighbor 10.0.0.0 (AS 65001), exporting
  only its system address 2.2.2.2/32.

Both sides use explicit import (`accept-all`) and export policies, so the SR OS
eBGP default-reject behavior plays no part. Null encapsulation on both ends
keeps the link free of VLAN tags, so the only thing under test is the `sap`
binding.

## What the device does

The SAP-bound interface is up, and the eBGP session between VPRN RED and r2's
Base router is established over it. r1's RED route-table holds
`2.2.2.2/32` via BGP, next hop 10.0.0.1, and r2's Base route-table holds
`172.16.1.1/32` via BGP, next hop 10.0.0.0. The result was the same across
fresh deployments, after clearing the session from either side, after
disabling and re-enabling r1's SAP port, and after bringing either side's BGP
up before the other's.

`checks.yaml` checks this from r2's side (the SR OS checks read the Base
router): the session to 10.0.0.0 is established and 172.16.1.1/32 is in r2's
route table. Every session in the lab is meant to be up.

## What Batfish does

As of batfish/batfish#10709, Batfish reads only `port` as a VPRN interface's
binding, so it converts "RED.to-r2" to a LOOPBACK. There is no layer-3 edge
between r1 and r2, the eBGP session is not established, and the BGP-learned
routes are missing on both nodes: `test_main_rib_routes` on r1 and r2 and
`test_bgp_rib_routes` on r2 are expected failures in
`../validation/sickbay.yaml`. r1's RED BGP RIB is not collected (only the Base
router's BGP RIB is), so r1's `test_bgp_rib_routes` does not see the gap.
