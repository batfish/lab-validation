# frr_bgp_remove_private_as

Tests what FRR does with `neighbor X remove-private-AS` (without `all`)
when the AS path has both public and private AS numbers: FRR keeps the
private AS numbers. It removes them only from a path that has private AS
numbers only.

## Topology

Four containerlab `frr` nodes (FRR 10.7.1).

| Node | AS    | Links                                                   |
| ---- | ----- | ------------------------------------------------------- |
| r1   | 64500 | eth1 10.0.12.0/31 to r2 eth1 (eBGP, sender, public AS)  |
|      |       | eth2 10.0.13.0/31 to r3 eth1 (eBGP, receiver)           |
|      |       | eth3 10.0.14.0/31 to r4 eth1 (eBGP, sender, private AS) |
| r2   | 64496 |                                                         |
| r3   | 64511 |                                                         |
| r4   | 64512 |                                                         |

r1 is the router under test. It accepts every route from r2 and r4 and
sends every route to r3 (`route-map ALL`), with
`neighbor 10.0.13.1 remove-private-AS`. r2 originates two prefixes and
prepends the private AS 64512 to one of them in its outbound route map.
r4, in the private AS 64512, originates one prefix. r3 originates nothing.

| Prefix         | From | AS path on r1 | Kind of path              |
| -------------- | ---- | ------------- | ------------------------- |
| 192.0.2.0/26   | r2   | 64496 64512   | public and private AS     |
| 192.0.2.64/26  | r2   | 64496         | public AS only (control)  |
| 192.0.2.128/26 | r4   | 64512         | private AS only (control) |

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format.

## Results

The AS path of each prefix on r3 (`show bgp vrf all ipv4 unicast json`):

| Prefix         | FRR               | Batfish     |
| -------------- | ----------------- | ----------- |
| 192.0.2.0/26   | 64500 64496 64512 | 64500 64496 |
| 192.0.2.64/26  | 64500 64496       | 64500 64496 |
| 192.0.2.128/26 | 64500             | 64500       |

Batfish 2026.12.10.3967 (a main-branch build) removes the private AS 64512
from the mixed path of 192.0.2.0/26 (batfish/batfish#10618). The two
controls agree: a path without a private AS is unchanged, and a path with
only private AS numbers loses them.

`test_bgp_rib_routes` on r3 is sickbayed for the AS path of 192.0.2.0/26:
batfish/batfish#10618. The main RIB of r3 agrees, because it does not hold
the AS path. `checks.yaml` verifies that r3 has the three prefixes; no
check type asserts an AS path.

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
  --name frr_bgp_remove_private_as --collected-dir collected --snapshots-dir snapshots
```
