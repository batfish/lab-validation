# frr_static_route_uniqueness

Tests which static route FRR keeps when one prefix is configured twice
with the same next hop (batfish/batfish#5841).

FRR keeps one static route per prefix and next hop. The distance is not
part of what makes a route distinct, so a second `ip route` that differs
from the first only in its distance replaces it. `Null0`, `blackhole` and
`reject` are one next hop, so a second line with any of them replaces a
first line with another of them. Routes with different next hops are kept
side by side.

## Topology

Two containerlab `frr` nodes (FRR 10.7.1).

| r1   | r2   | Subnet       |
| ---- | ---- | ------------ |
| eth1 | eth1 | 10.0.12.0/31 |

r2 has only its address. It gives r1's IP next hop (10.0.12.1) and
interface next hop (eth1) a live link.

`configs/<node>.conf` are the startup `frr.conf` files. FRR applies them
line by line, in order.

## Cases

All are on r1. Each prefix has two `ip route` lines, in this order.

| Prefix       | First line  | Second line     | FRR keeps                                |
| ------------ | ----------- | --------------- | ---------------------------------------- |
| 192.0.2.1/32 | `Null0`     | `Null0 250`     | Null0, distance 250                      |
| 192.0.2.2/32 | `Null0 250` | `Null0`         | Null0, distance 1                        |
| 192.0.2.3/32 | `blackhole` | `Null0 250`     | Null0, distance 250                      |
| 192.0.2.4/32 | `reject`    | `blackhole 250` | blackhole, distance 250                  |
| 192.0.2.5/32 | `10.0.12.1` | `10.0.12.1 250` | 10.0.12.1, distance 250                  |
| 192.0.2.6/32 | `eth1`      | `eth1 250`      | eth1, distance 250                       |
| 192.0.2.7/32 | `10.0.12.1` | `Null0 250`     | both; 10.0.12.1 (distance 1) is selected |

FRR's running config has one line for each of 192.0.2.1 to .6, the one it
kept, and two for 192.0.2.7. 192.0.2.2/32 and 192.0.2.7/32 are controls:
there the route at distance 1 is also the one a model that keeps both
lines would select.

Every route that the lab checks ends on a blackhole, IP or interface next
hop. A `reject` route that FRR keeps is listed in its route JSON as
`"reject": true` with no `"blackhole"` key. That is why `reject` appears
only as a first line, which a later line replaces.

## Batfish

Batfish is given the startup configs (`configs_from_startup` in
`checks.yaml`), wrapped in the Cumulus concatenated format. The running
config would not show the gap, because it prints only the route FRR kept.

Batfish keeps both routes of each pair, so it selects distance 1 for
192.0.2.1/32, .3, .4, .5 and .6, where FRR has distance 250
(batfish/batfish#5841). That is why `test_main_rib_routes` is sickbayed
on r1.

## Build

```bash
# On the EC2 host:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name frr_static_route_uniqueness --collected-dir collected --snapshots-dir snapshots
```
