# frr_bgp_graceful_shutdown

Tests what FRR does with a route that carries the GRACEFUL_SHUTDOWN
community (65535:0, RFC 8326): on a route from an eBGP peer, FRR sets the
local preference to 0 after the inbound route map, with no configuration.

## Topology

Four containerlab `frr` nodes (FRR 10.7.1).

| Node | AS    | Links                                         |
| ---- | ----- | --------------------------------------------- |
| r1   | 64500 | eth1 10.0.12.0/31 to r2 eth1 (eBGP, customer) |
|      |       | eth2 10.0.13.0/31 to r3 eth1 (eBGP, provider) |
|      |       | eth3 10.0.14.0/31 to r4 eth1 (iBGP)           |
| r2   | 64496 |                                               |
| r3   | 64511 |                                               |
| r4   | 64500 |                                               |

r1 is the router under test. Its inbound route maps set local preference
200 on every route from r2 (`FROM-CUSTOMER`) and 100 on every route from r3
(`FROM-PROVIDER`). It advertises nothing (`route-map NONE out`), so the
other three tables hold only their own routes. r2, r3 and r4 originate the
prefixes below. Each prefix reaches r1 on two paths:

| Prefix         | Path 1 (peer, community, local preference) | Path 2 (peer, local preference) |
| -------------- | ------------------------------------------ | ------------------------------- |
| 192.0.2.0/26   | r2 eBGP, `65535:0`, route map sets 200     | r3 eBGP, route map sets 100     |
| 192.0.2.64/26  | r2 eBGP, none, route map sets 200          | r3 eBGP, route map sets 100     |
| 192.0.2.128/26 | r4 iBGP, `65535:0`, r4 sends 150           | r3 eBGP, route map sets 100     |

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format.

## Results

FRR's selection on r1 (`show bgp vrf all ipv4 unicast json`, fields
`locPrf` and `selectionReason`):

| Prefix         | r1 selects | Reason                                                                   |
| -------------- | ---------- | ------------------------------------------------------------------------ |
| 192.0.2.0/26   | r3, 100    | Local Pref: the path from r2 has `65535:0`, so FRR gives it 0            |
| 192.0.2.64/26  | r2, 200    | Local Pref (control: no community)                                       |
| 192.0.2.128/26 | r4, 150    | Local Pref (control: FRR does not lower an iBGP path with the community) |

Batfish 2026.08.27.3685 keeps local preference 200 on the path from r2 for
192.0.2.0/26 and selects it (batfish/batfish#10557). The two controls
agree. The third prefix guards against a fix that lowers every path with
the community: FRR does it only for eBGP peers.

`test_bgp_rib_routes` and `test_main_rib_routes` on r1 are sickbayed for
192.0.2.0/26: batfish/batfish#10557. `checks.yaml` verifies the next hop
r1 installs for each prefix.

A second gap shows in this snapshot. FRR writes `set community 65535:0` of
the startup configs as `set community graceful-shutdown` in the running
config. Batfish 2026.08.27.3685 does not recognize that line on r2 and r4
(parse warning), so in Batfish the two routes reach r1 without the
community. With the numeric form in the configs Batfish keeps the
community and still selects the path from r2 with local preference 200, so
the sickbayed failure does not depend on this gap. The lab can pass only
when both are fixed.

Interface properties are sickbayed for the loopback bandwidth mismatch in
batfish/lab-validation#43.

## Build

```bash
# On the EC2 host:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name frr_bgp_graceful_shutdown --collected-dir collected --snapshots-dir snapshots
```
