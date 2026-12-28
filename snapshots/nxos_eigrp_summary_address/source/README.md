# nxos_eigrp_summary_address

Tests EIGRP route summarization on Cisco NX-OS 10.3(9) (N9Kv), for
batfish/batfish#10718.

batfish/batfish#8312 reports that EIGRP auto-summary does not aggregate
routes on NX-OS. NX-OS 10.3(9) has no auto-summary command: `autosummary`
and `auto-summary` are rejected as invalid under `router eigrp` and under
its `address-family ipv4 unicast`. EIGRP on NX-OS never summarizes at a
classful boundary by itself. The way NX-OS summarizes EIGRP routes is the
interface command `ip summary-address eigrp <as> <prefix>`, and that is
what this lab tests.

## Topology

Two N9Kv switches, r1 and r2, run EIGRP AS 1 on every interface over one
link.

| Node | lo0           | lo1           | lo2           | Ethernet1/1  |
| ---- | ------------- | ------------- | ------------- | ------------ |
| r1   | 10.255.0.1/32 | 172.16.1.1/24 | 172.16.2.1/24 | 10.1.12.1/24 |
| r2   | 10.255.0.2/32 | 172.30.1.1/24 |               | 10.1.12.2/24 |

r1 has `ip summary-address eigrp 1 172.16.0.0/16` on Ethernet1/1. r2 has
no summary.

## Results

- r1 advertises 172.16.0.0/16 to r2 in place of 172.16.1.0/24 and
  172.16.2.0/24. r2 installs 172.16.0.0/16 via 10.1.12.1 (EIGRP
  internal, [90/130816]) and has no route to either /24.
- r1 installs 172.16.0.0/16 via Null0 as an EIGRP discard route at
  administrative distance 5 ([5/128320]).
- r1's loopback0 (10.255.0.1/32) is outside the summary and reaches r2
  unchanged.
- r2's 172.30.1.0/24 reaches r1 as a /24, although it is in the
  classful network 172.30.0.0/16 and the link is in 10.0.0.0/8: NX-OS
  does not summarize at classful boundaries.

`checks.yaml` verifies that the EIGRP adjacency is up and the routes
above are present: r2's summary route and r1's loopback, r1's routes to
r2's loopback and 172.30.1.0/24, and r1's discard route.

Batfish does not model `ip summary-address eigrp` on NX-OS, so it
predicts the two /24s on r2 and no discard route on r1;
`test_main_rib_routes` is sickbayed on both nodes for
batfish/batfish#10718.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name nxos_eigrp_summary_address --collected-dir collected --snapshots-dir snapshots
```
