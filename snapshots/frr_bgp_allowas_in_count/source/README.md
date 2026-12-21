# frr_bgp_allowas_in_count

Tests what FRR does with the count of `neighbor X allowas-in N`: FRR
accepts a route whose AS path has the router's own AS at most N times and
drops a route that has it more often.

## Topology

Two containerlab `frr` nodes (FRR 10.7.1).

| Node | AS    | Links                               |
| ---- | ----- | ----------------------------------- |
| r1   | 64500 | eth1 10.0.12.0/31 to r2 eth1 (eBGP) |
| r2   | 64496 |                                     |

r1 is the router under test. It has `neighbor 10.0.12.1 allowas-in 1` and
accepts every route from r2 (`route-map ALL`). r2 originates the three
prefixes below and prepends r1's AS 64500 in its outbound route map.

| Prefix         | AS path that r2 sends | r1's own AS in the path |
| -------------- | --------------------- | ----------------------- |
| 192.0.2.0/26   | 64496 64500           | once                    |
| 192.0.2.64/26  | 64496 64500 64500     | twice                   |
| 192.0.2.128/26 | 64496                 | not at all (control)    |

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format.

## Results

What r1 has (`show bgp vrf all ipv4 unicast json` on r1):

| Prefix         | FRR | Batfish |
| -------------- | --- | ------- |
| 192.0.2.0/26   | yes | yes     |
| 192.0.2.64/26  | no  | yes     |
| 192.0.2.128/26 | yes | yes     |

Batfish 2026.12.10.3967 (a main-branch build) accepts 192.0.2.64/26, whose
path has r1's AS twice, and installs it (batfish/batfish#10619): it
applies `allowas-in` without the count, with no parse warning.

`test_bgp_rib_routes` and `test_main_rib_routes` on r1 are sickbayed for
192.0.2.64/26: batfish/batfish#10619. `checks.yaml` verifies the routes
that are present; no check type asserts that a prefix is absent.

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
  --name frr_bgp_allowas_in_count --collected-dir collected --snapshots-dir snapshots
```
