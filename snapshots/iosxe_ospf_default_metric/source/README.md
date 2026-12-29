# iosxe_ospf_default_metric

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running OSPF process 1, for batfish/batfish#6336: which
redistributed routes the `default-metric` command under `router ospf`
applies to.

```text
  r1 Gi2 (.1) ------ 10.12.0.0/30, area 0 ------ Gi2 (.2) r2
  Lo0 10.0.0.1 (area 0)                          Lo0 10.0.0.2 (area 0)
                                                 Lo1 192.0.2.1/24 (not in OSPF)
                                                 static 198.51.100.0/24 -> Null0
```

The link is `ip ospf network point-to-point` with `ip ospf cost 10`. r2's
`router ospf 1` has

```text
 redistribute connected subnets
 redistribute static subnets
 default-metric 100
```

and neither `redistribute` line sets a `metric` or a route-map. r1 learns
r2's Loopback1 network and r2's static route only as external type 2
routes.

Both redistributed networks are classful (192.0.2.0/24 and 198.51.100.0/24
are class C). IOS-XE 17 redistributes subnets into OSPF by default and
drops the `subnets` keyword from the running config, which shows only
`redistribute connected` and `redistribute static`. Batfish reads a
`redistribute` line without `subnets` on IOS as redistributing classful
networks only, so a non-classful prefix would be missing from Batfish's
routes for a reason other than the metric.

## What the devices do

`default-metric 100` sets the metric of the redistributed static route
but not that of the redistributed connected network, which keeps the
default external metric 20. On r1:

- `O E2 198.51.100.0/24 [110/100] via 10.12.0.2` (static)
- `O E2 192.0.2.0/24 [110/20] via 10.12.0.2` (connected)

r2's type 5 LSAs carry the same metrics (100 and 20). The result was the
same after the link and Loopback1 were flapped, after `clear ip ospf
process` on each router, and after the redistribution and
`default-metric` were removed and configured again in another order.

## What Batfish does

batfish/batfish#6336: Batfish applies `default-metric` to routes
redistributed from every protocol, connected included, so on r1 it has
192.0.2.0/24 at metric 100 rather than 20. Its 198.51.100.0/24 at metric 100
matches the device. `test_main_rib_routes` on r1 fails on that one route;
see `validation/sickbay.yaml`.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

`checks.yaml` checks that the link is up on both routers, that each
router has the other's Loopback0 (the adjacency is full), and that r1 has
both of r2's redistributed networks.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_ospf_default_metric --collected-dir collected --snapshots-dir snapshots
```
