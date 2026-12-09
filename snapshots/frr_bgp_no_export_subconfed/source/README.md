# frr_bgp_no_export_subconfed

Tests what FRR does with a route that carries the NO_EXPORT_SUBCONFED
community (65535:65283, RFC 1997; `local-AS` in FRR): FRR does not
advertise it to an eBGP peer, with no configuration.

## Topology

Four containerlab `frr` nodes (FRR 10.7.1).

| Node | AS    | Links                                         |
| ---- | ----- | --------------------------------------------- |
| r1   | 64500 | eth1 10.0.12.0/31 to r2 eth1 (eBGP, sender)   |
|      |       | eth2 10.0.13.0/31 to r3 eth1 (eBGP, receiver) |
|      |       | eth3 10.0.14.0/31 to r4 eth1 (iBGP, receiver) |
| r2   | 64496 |                                               |
| r3   | 64511 |                                               |
| r4   | 64500 |                                               |

r1 is the router under test. It accepts every route from r2 and has no
filter toward r3 (`route-map ALL`) or r4. r2 originates the three prefixes
below and sets the community in its outbound route map. r3 and r4
originate nothing.

| Prefix         | Community that r2 sets                        |
| -------------- | --------------------------------------------- |
| 192.0.2.0/26   | `local-AS` (NO_EXPORT_SUBCONFED, 65535:65283) |
| 192.0.2.64/26  | none                                          |
| 192.0.2.128/26 | `no-export` (NO_EXPORT, 65535:65281)          |

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format.

## Results

What r1 advertises (`show bgp vrf all ipv4 unicast json` on r3 and r4):

| Prefix         | r3 (eBGP) has it | r4 (iBGP) has it | FRR's note on r1                  |
| -------------- | ---------------- | ---------------- | --------------------------------- |
| 192.0.2.0/26   | no               | yes              | "not advertised outside local AS" |
| 192.0.2.64/26  | yes              | yes              | (control: no community)           |
| 192.0.2.128/26 | no               | yes              | "not advertised to EBGP peer"     |

Batfish 2026.08.27.3685 and the main-branch build 2026.12.08.3965
advertise 192.0.2.0/26 to r3, with the community still on the route
(batfish/batfish#10573). Batfish holds back 192.0.2.128/26 as FRR
does, so it honors NO_EXPORT but not NO_EXPORT_SUBCONFED. The rows of r4
guard against a fix that also stops the advertisement to iBGP peers.

`test_bgp_rib_routes` and `test_main_rib_routes` on r3 are sickbayed for
192.0.2.0/26: batfish/batfish#10573. `checks.yaml` verifies the
routes that are present; no check type asserts that a prefix is absent.

r1 uses `next-hop-self force` toward r4. For these routes, which r1
learned from an eBGP peer, plain `next-hop-self` gives the same result on
FRR. Batfish applies only the `force` form to an iBGP neighbor, and with
the plain form r4 has none of the three routes in Batfish. The lab uses
`force` so that it shows one difference only.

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
  --name frr_bgp_no_export_subconfed --collected-dir collected --snapshots-dir snapshots
```
