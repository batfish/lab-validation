# junos_ospf_area_range_override_metric

Tests the metric Junos 25.4R1.12 (vJunos-router) gives an OSPF summary
LSA built from `area-range ... override-metric`, against one built from
a plain `area-range`, in both directions across the ABR, and for a
range equal to the ABR's own area 0 link (batfish/batfish#6075).

## Topology

abr1 (Junos 25.4R1.12 (vJunos-router)) is the area border router under
test; r0 and r1 are FRR 10.7.1. r0 is in area 0 and r1 in area 1. Both
links are point-to-point with cost 10.

| Node | lo                                          | eth1 / ge-0/0/0 | eth2 / ge-0/0/1 |
| ---- | ------------------------------------------- | --------------- | --------------- |
| r0   | 10.255.0.10/32, 172.16.1.1/32               | 10.0.1.0/31     |                 |
| abr1 | 10.255.0.1/32                               | 10.0.1.1/31     | 10.11.0.0/31    |
| r1   | 10.255.1.1/32, 182.42.1.1/32, 182.43.1.1/32 | 10.11.0.1/31    |                 |

The loopbacks of r0 and r1 have cost 1 and are in area 0 and area 1.
abr1 summarizes each area into the other with:

```
area 0.0.0.0 {
    area-range 10.0.1.0/31 override-metric 200;    /* abr1's own link to r0 */
    area-range 172.16.0.0/16 override-metric 301;  /* r0's 172.16.1.1/32 */
}
area 0.0.0.1 {
    area-range 182.42.0.0/17 override-metric 201;  /* r1's 182.42.1.1/32 */
    area-range 182.43.0.0/17;                      /* r1's 182.43.1.1/32 */
}
```

## Results

abr1 originates the 182.42.0.0/17 summary LSA into area 0 with metric
201, ignoring its component's cost of 11, and the 182.43.0.0/17 summary
LSA with metric 11, the cost of its only component. Into area 1 it
originates 172.16.0.0/16 at 301 and 10.0.1.0/31 at 200. 10.0.1.0/31 is
both the range and its only component, abr1's own area 0 link of cost
10; abr1 advertises it only as the summary, at 200. abr1 installs a
Discard route for each range except 10.0.1.0/31, where its Direct route
is active. `checks.yaml` verifies:

| Node | Prefix        | Next hop         | Metric |
| ---- | ------------- | ---------------- | ------ |
| abr1 | 182.42.1.1/32 | 10.11.0.1 (r1)   |        |
| abr1 | 182.43.1.1/32 | 10.11.0.1 (r1)   |        |
| abr1 | 182.42.0.0/17 | Discard          |        |
| abr1 | 182.43.0.0/17 | Discard          |        |
| r0   | 182.42.0.0/17 | 10.0.1.1 (abr1)  | 211    |
| r0   | 182.43.0.0/17 | 10.0.1.1 (abr1)  | 21     |
| abr1 | 172.16.1.1/32 | 10.0.1.0 (r0)    |        |
| r1   | 10.0.1.0/31   | 10.11.0.0 (abr1) | 210    |
| r1   | 172.16.0.0/16 | 10.11.0.0 (abr1) | 311    |

The metrics are checked on the FRR nodes only. The Junos
`route_next_hops` check compares a route's MED, or its metric if it has
no MED.

## Batfish

Batfish predicts the three summaries built from OSPF-learned components
at the device's metrics. For the range equal to abr1's own link it
also advertises the link itself into area 1 at its cost, and predicts
10.0.1.0/31 at 20 on r1 where the device has 210, so
`test_main_rib_routes` on r1 is sickbayed for batfish/batfish#6075.

## Build

```bash
# On the EC2 host:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name junos_ospf_area_range_override_metric --collected-dir collected --snapshots-dir snapshots
```
