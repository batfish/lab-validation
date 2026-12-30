# frr_ospf_redistribute_metric

Tests what FRR originates for `redistribute static metric N metric-type T
route-map RM` under `router ospf` when the route-map also sets a metric and
a metric type (batfish/batfish#10797).

## Topology

Two containerlab `frr` nodes (FRR 10.7.1) on one OSPF point-to-point link
of cost 10, both in area 0.

| Node | lo            | eth1         |
| ---- | ------------- | ------------ |
| asbr | 10.255.0.1/32 | 10.0.12.0/31 |
| nbr  | 10.255.0.2/32 | 10.0.12.1/31 |

asbr has three blackhole static routes and

```
router ospf
 redistribute static metric 50 metric-type 1 route-map STATIC_TO_OSPF
```

where `STATIC_TO_OSPF` entry 10 matches 10.100.1.0/24 and sets metric 20,
type 1; entry 20 matches 10.100.2.0/24 and sets metric 20, type 2; entry 30
matches 10.100.3.0/24 and sets nothing.

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format, the only form in which Batfish reads FRR
outside SONiC.

## Results

FRR accepts the line and prints it back unchanged in its running config.
A metric or metric type that the route-map sets wins over the line's; a
route the route-map permits without setting them takes the line's. nbr
installs:

| Prefix        | LSA type | LSA metric | nbr's RIB metric |
| ------------- | -------- | ---------- | ---------------- |
| 10.100.1.0/24 | 1        | 20         | 30               |
| 10.100.2.0/24 | 2        | 20         | 20               |
| 10.100.3.0/24 | 1        | 50         | 60               |

all via 10.0.12.0. `checks.yaml` verifies these routes, and the type and
metric of the LSAs for 10.100.2.0/24 and 10.100.3.0/24, on the running lab.

Batfish does not recognize `metric` or `metric-type` on this line and
drops it, so it originates no external routes: `test_main_rib_routes` on
nbr and `test_recognized_lines` on asbr are expected failures for
batfish/batfish#10797.

## Build

```bash
# On the EC2 host:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name frr_ospf_redistribute_metric --collected-dir collected --snapshots-dir snapshots
```
