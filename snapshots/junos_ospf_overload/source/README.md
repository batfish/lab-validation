# junos_ospf_overload

Tests which links Junos 25.4R1.12 (vJunos-router) advertises with the max metric under
`protocols ospf overload`.

## Topology

The topology is the one in frr_ospf_max_metric_router_lsa, plus a
broadcast link between abr1 and r1. abr1 (Junos 25.4R1.12 (vJunos-router)) is the router
under test; r0, abr2 and r1 are FRR 10.7.1. r0 is in area 0, r1 in
area 1, and abr1 and abr2 connect them. The abr1 path uses cost-10
links and the abr2 path cost-40000 links.

| Node | lo             | eth1         | eth2         | eth3         |
| ---- | -------------- | ------------ | ------------ | ------------ |
| r0   | 10.255.0.10/32 | 10.0.1.0/31  | 10.0.2.0/31  |              |
| abr1 | 10.255.0.1/32  | 10.0.1.1/31  | 10.11.0.0/31 | 10.13.0.1/24 |
| abr2 | 10.255.0.2/32  | 10.0.2.1/31  | 10.12.0.0/31 |              |
| r1   | 10.255.1.1/32  | 10.11.0.1/31 | 10.12.0.1/31 | 10.13.0.2/24 |

abr1's loopback (cost 3) and eth3 (broadcast, cost 7) are in area 1
and are not passive. r1 does not run OSPF on eth3, so abr1 has no
neighbor there.

## Results

abr1 advertises its link to r1 with the max metric, so r0 reaches r1's
loopback through abr1 at 10 + 65535. It advertises its loopback (cost 3) and eth3 (cost 7) at their own cost, so abr2 reaches them through r1
at 40013 and 40017. abr1's summary LSAs keep their real cost, so r0 reaches area 1 through abr1. abr1 also adds 65535 to its own routes through its links. `checks.yaml` verifies:

| Node | Prefix        | Next hop         | Metric |
| ---- | ------------- | ---------------- | ------ |
| r0   | 10.255.1.1/32 | 10.0.1.1 (abr1)  | 65545  |
| r1   | 10.255.0.1/32 | 10.11.0.0 (abr1) | 13     |
| abr2 | 10.255.0.1/32 | 10.12.0.1 (r1)   | 40013  |
| abr2 | 10.13.0.0/24  | 10.12.0.1 (r1)   | 40017  |
| r0   | 10.255.0.1/32 | 10.0.1.1 (abr1)  | 13     |
| r0   | 10.13.0.0/24  | 10.0.1.1 (abr1)  | 17     |

Batfish ignores process-level `overload` (batfish/batfish#10539; it converts only `topology default overload`), so it maxes nothing: `test_main_rib_routes` is sickbayed on abr1, r0 and r1.

`test_interface_properties` is sickbayed on the FRR nodes for the
loopback bandwidth mismatch in batfish/lab-validation#43.

## Build

```bash
# On the EC2 host:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name junos_ospf_overload --collected-dir collected --snapshots-dir snapshots
```
