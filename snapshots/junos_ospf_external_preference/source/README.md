# junos_ospf_external_preference

Tests the preference Junos 25.4R1.12 (vJunos-router) gives OSPF external
routes under `protocols ospf external-preference`, for
batfish/batfish#6076.

## Topology

r0 (Junos 25.4R1.12 (vJunos-router)) is the router under test; r1 is
FRR 10.7.1. They share one point-to-point OSPF link in area 0.

| Node | lo            | eth1 (r0: ge-0/0/0) |
| ---- | ------------- | ------------------- |
| r0   | 10.255.0.1/32 | 10.0.0.0/31         |
| r1   | 10.255.0.2/32 | 10.0.0.1/31         |

r0 sets `external-preference 4294967295`, the value in
batfish/batfish#6076 and the largest Junos accepts. It leaves the
internal `preference` at its default. r1 redistributes two static
discard routes into OSPF. A route map makes 170.0.77.6/32 type 1 (E1)
and 170.0.77.5/32 type 2 (E2).

## Results

r0 installs both external routes as active with preference 4294967295.
It installs r1's loopback, an OSPF internal route, with the default
preference 10:

| Prefix        | Type     | Preference | Metric |
| ------------- | -------- | ---------- | ------ |
| 10.255.0.2/32 | internal | 10         | 1      |
| 170.0.77.5/32 | E2       | 4294967295 | 20     |
| 170.0.77.6/32 | E1       | 4294967295 | 21     |

The result was the same after the lab was redeployed, after the
adjacency was cleared and its link flapped, after r1 withdrew and
re-added the redistribution, and after OSPF on r0 was deactivated and
reactivated.

`test_main_rib_routes[r0-junos]` compares each route's preference with
Batfish's administrative distance.

`checks.yaml` checks that r1's link is up, that r0 has all three
routes, and that r1 has r0's loopback.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name junos_ospf_external_preference --collected-dir collected --snapshots-dir snapshots
```
