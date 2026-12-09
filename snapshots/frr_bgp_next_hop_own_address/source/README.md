# frr_bgp_next_hop_own_address

Tests what FRR does with a route whose NEXT_HOP is the receiving router's
own address: FRR ignores the route (RFC 4271, sections 5.1.3 and 6.3),
with no configuration.

## Topology

Three containerlab `frr` nodes (FRR 10.7.1).

| Node | AS    | Links                               |
| ---- | ----- | ----------------------------------- |
| r1   | 64500 | eth1 10.0.12.0/31 to r2 eth1 (eBGP) |
|      |       | eth2 10.0.13.0/31 to r3 eth1 (eBGP) |
| r2   | 64496 |                                     |
| r3   | 64511 |                                     |

r1 is the router under test. It accepts every route (`route-map ALL in`)
and advertises nothing (`route-map NONE out`), so the other two tables
hold only their own routes. r2 and r3 originate the same two prefixes. r3
prepends its AS twice, so r2's path is the shorter one. Each prefix
reaches r1 on two paths:

| Prefix        | Path 1 (peer, next hop, AS path)        | Path 2 (peer, next hop, AS path) |
| ------------- | --------------------------------------- | -------------------------------- |
| 192.0.2.0/26  | r2, 10.0.12.0 (r1's own address), 64496 | r3, 10.0.13.1, 64511 64511 64511 |
| 192.0.2.64/26 | r2, 10.0.12.1, 64496                    | r3, 10.0.13.1, 64511 64511 64511 |

r2 sets the next hop of 192.0.2.0/26 in its outbound route map
(`set ip next-hop 10.0.12.0`).

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format.

## Results

FRR's selection on r1 (`show bgp vrf all ipv4 unicast json`):

| Prefix        | r1 selects    | Reason                                                          |
| ------------- | ------------- | --------------------------------------------------------------- |
| 192.0.2.0/26  | r3, 10.0.13.1 | r2's path is not in the table: its next hop is r1's own address |
| 192.0.2.64/26 | r2, 10.0.12.1 | AS Path (control: r2's path has r2's address as next hop)       |

Batfish 2026.08.27.3685 and the main-branch build 2026.12.08.3965 keep
r2's path for 192.0.2.0/26, select it for its shorter AS path, and install
the route with next hop 10.0.12.0, which is r1's own interface address
(batfish/batfish#10574). The control agrees.

`test_bgp_rib_routes` and `test_main_rib_routes` on r1 are sickbayed for
192.0.2.0/26: batfish/batfish#10574. `checks.yaml` verifies the next
hop r1 installs for each prefix.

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
  --name frr_bgp_next_hop_own_address --collected-dir collected --snapshots-dir snapshots
```
