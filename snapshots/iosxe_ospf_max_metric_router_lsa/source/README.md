# iosxe_ospf_max_metric_router_lsa

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running OSPF process 100, for batfish/batfish#6070: which
links Cisco IOS advertises with the max metric under
`max-metric router-lsa` (no `include-stub`). The topology and addresses
are those of the configs attached to that issue. Batfish computes the
same OSPF metrics as the devices.

```text
  |-------- area 0 --------|-------- area 1 --------|
  r1 ------------------- r0 ---------------------- r2
  Gi2 .2   203.248.141.0/26  Gi2 .1   Gi3 .129  200.91.98.128/27  Gi2 .130
  |                                                  |
  Gi3 .1 -------------- 188.98.128.0/22 ------------ Gi3 .2
         (OSPF on r1 only, area 0)            (no OSPF on r2)
```

| Node | Loopback0 (area)  | Gi2                  | Gi3                       |
| ---- | ----------------- | -------------------- | ------------------------- |
| r0   | 10.255.0.0/32 (0) | 203.248.141.1/26 (0) | 200.91.98.129/27 (1)      |
| r1   | 10.255.0.1/32 (0) | 203.248.141.2/26 (0) | 188.98.128.1/22 (0)       |
| r2   | 10.255.0.2/32 (1) | 200.91.98.130/27 (1) | 188.98.128.2/22 (no OSPF) |

`r1` has `max-metric router-lsa`. Its Gi3 is put in area 0 by
`network 128.0.0.0 127.255.255.255 area 0`, as in the issue; r2 does not
run OSPF on the other end, so r1 has no neighbor there. Every link is
the default broadcast type with the default cost 1 (1 Gb/s, reference
bandwidth 100 Mb/s). r1 and r2 have `ip ospf priority 0`, so r0 is the
DR on both links whichever router boots first.

`r0` is the ABR. `r2`'s 188.98.128.0/22 is connected and is not in OSPF.

## What the devices do

r1 advertises its transit link (Gi2, to the DR r0) with metric 65535,
and its stub links, Loopback0 and Gi3 with no neighbor, at their own
cost 1 (RFC 6987). Both of r1's OSPF links are in area 0; the lab does
not test `max-metric` on a link in another area.

| Node | Prefix           | Type | Next hop      | Metric |
| ---- | ---------------- | ---- | ------------- | ------ |
| r0   | 188.98.128.0/22  | O    | 203.248.141.2 | 2      |
| r0   | 10.255.0.1/32    | O    | 203.248.141.2 | 2      |
| r0   | 10.255.0.2/32    | O    | 200.91.98.130 | 2      |
| r1   | 10.255.0.0/32    | O    | 203.248.141.1 | 65536  |
| r1   | 10.255.0.2/32    | O IA | 203.248.141.1 | 65537  |
| r1   | 200.91.98.128/27 | O IA | 203.248.141.1 | 65536  |
| r2   | 10.255.0.0/32    | O IA | 200.91.98.129 | 2      |
| r2   | 10.255.0.1/32    | O IA | 200.91.98.129 | 3      |
| r2   | 203.248.141.0/26 | O IA | 200.91.98.129 | 2      |

r0 reaches r1's stub links at 2 (its own cost 1 to the network plus
r1's stub cost 1), not 65536. r1's own routes all leave through its
transit link and so cost 65535 plus the rest: max-metric changes r1's
own SPF as well. r0's summary LSAs into area 1 keep their real cost.

## What Batfish does

Batfish computes the same metrics on every node; no test is sickbayed.
batfish/batfish#6070 reported 65536 for r0's route to 188.98.128.0/22.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

`checks.yaml` checks that every link is up and that each router has
routes that need both adjacencies (r0-r1 in area 0, r0-r2 in area 1)
to be full. No session is down by design.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_ospf_max_metric_router_lsa --collected-dir collected --snapshots-dir snapshots
```
