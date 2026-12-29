# iosxe_ospf_max_metric_summary_lsa

Four Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running OSPF process 100, for batfish/batfish#6071: an ABR
with `max-metric router-lsa summary-lsa 8007324` advertises its area 0
networks into area 1 with metric 8007324, and that does not change
when an area 0 neighbor on one of those networks has
`max-metric router-lsa` of its own. Batfish computes the same routes,
including the one the issue reports as missing.

```text
  |------------- area 0 -------------|------ area 1 ------|
  r1 ---- 174.147.240.0/21 ---- r0 ---- 134.31.0.0/17 ---- r2
  |                             |                          |
  |                             +--- 174.148.240.0/21 --- r3 (area 0)
  |                                                        |
  +------------- 131.157.254.248/29 (no OSPF) -------------+
```

| Link    | Subnet             | Area    | Interfaces              |
| ------- | ------------------ | ------- | ----------------------- |
| r0 - r1 | 174.147.240.0/21   | 0       | Gi2 (.1) - Gi2 (.2)     |
| r0 - r2 | 134.31.0.0/17      | 1       | Gi3 (.1) - Gi2 (.2)     |
| r0 - r3 | 174.148.240.0/21   | 0       | Gi4 (.1) - Gi2 (.2)     |
| r1 - r2 | 131.157.254.248/29 | no OSPF | Gi3 (.249) - Gi3 (.250) |

The addresses and the `max-metric` commands are those of the configs
attached to batfish/batfish#6071. Every OSPF interface is the default
broadcast network type with `ip ospf cost 1`. Router IDs are set
explicitly (10.0.0.1 to 10.0.0.4 for r0 to r3).

- `r0` is the ABR, with `max-metric router-lsa summary-lsa 8007324`.
- `r1` is in area 0 with `max-metric router-lsa`.
- `r3` is in area 0 with no max-metric: the control for `r1`.
- `r2` is in area 1; its only OSPF neighbor is `r0`. Its link to `r1`
  does not run OSPF and gives it only a connected route.

## What the devices do

See the collected `show/r2/show_ip_route.txt`: `r2` has both area 0
networks, 174.147.240.0/21 (r0-r1, where r1 has max-metric) and
174.148.240.0/21 (r0-r3, the control), as `O IA` routes via r0
(134.31.0.1) with metric 8007325: the summary-lsa metric 8007324 plus
r2's own interface cost 1. `max-metric router-lsa` on `r1` only raises
the cost of r1's own transit link in its router LSA (to 65535); it does
not change the summary LSA r0 originates for the segment.

`max-metric router-lsa` on `r0` shows in the other routers' routes:

- `r3` has 174.147.240.0/21 as `O` with metric 65536 (1 + r0's 65535)
  and 134.31.0.0/17 as `O IA` with metric 8007325.
- `r1` has 174.148.240.0/21 as `O` with metric 131070 (r1's own 65535 +
  r0's 65535) and 134.31.0.0/17 as `O IA` with metric 8072859
  (65535 + 8007324).

The routes and metrics are the same whichever router is DR on the
area 0 segments.

## What Batfish does

batfish/batfish#6071 reported that Batfish had no route on `r2` to the
r0-r1 network when `r1` has `max-metric router-lsa`, while it had the
route when `r1` does not. The issue's text calls that network
174.146.240.0/21; its attached configs have 174.147.240.0/21, which the
lab uses. Batfish now computes the same routes and
metrics as the devices on every router, and every test of this lab
passes, so there is no `validation/sickbay.yaml`.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

`checks.yaml` checks that every link is up and that each router has
routes that need its adjacencies to be up, including r2's two inter-area
routes.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_ospf_max_metric_summary_lsa --collected-dir collected --snapshots-dir snapshots
```
