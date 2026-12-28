# iosxe_ospf_default_information_originate

Four Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running OSPF process 100, for batfish/batfish#6068: which
OSPF default routes IOS originates and installs when more than one
router has `default-information originate`.

```text
               area 0                        area 1
   router1 ---------------- router0 ------------------------ router2
   10.0.0.11 Gi2        Gi2 10.0.0.10 Gi3                Gi2 10.0.0.12
       Gi3                    Gi4                               Gi3
        |                      | area 0                          |
        |                   router3 10.0.0.13 (Gi2)              |
        +------------------ not in OSPF -------------------------+
```

| Link              | Subnet             | Area     | Interfaces              |
| ----------------- | ------------------ | -------- | ----------------------- |
| router0 - router1 | 174.147.240.0/21   | 0        | Gi2 (.1) - Gi2 (.2)     |
| router0 - router2 | 134.31.0.0/17      | 1        | Gi3 (.1) - Gi2 (.2)     |
| router0 - router3 | 100.64.3.0/30      | 0        | Gi4 (.1) - Gi2 (.2)     |
| router1 - router2 | 131.157.254.248/29 | not OSPF | Gi3 (.249) - Gi3 (.250) |

The addressing and the router0/router1/router2 configuration follow the
configs attached to batfish/batfish#6068. OSPF links are
`ip ospf network point-to-point`. Each router's Loopback0 (its router ID)
is in OSPF, in area 1 for router2 and area 0 for the others. router0 is
the ABR.

- `router0`: `default-information originate always metric-type 1`.
- `router1`: `default-information originate`, with no default route of
  its own. The only default route it can have is the one it learns by OSPF.
- `router2`: no `default-information`.
- `router3`: `default-information originate` and
  `ip route 0.0.0.0 0.0.0.0 Null0`, so it does originate a default (E2,
  metric 1). It is not in the issue's configs; it is here so that router0
  has another router's default LSA it could install.

## What the devices do

- router0 and router3 each originate a type 5 LSA for 0.0.0.0/0. router1
  originates none: an OSPF route learned from the same process does not
  satisfy its conditional `default-information originate`. This was read
  from `show ip ospf database external` on the running lab, which is not
  among the collected files.
- router0 has **no** default route (`Gateway of last resort is not set`
  in `show/router0/show_ip_route.txt`), although router3's default LSA is
  in its database: a router that originates a default with
  `default-information originate` does not install another router's
  OSPF default. (With router0's `default-information originate` removed,
  router0 installs router3's default as `O*E2` via router3; put back, it
  drops it again.)
- router1 and router2 have `O*E1 0.0.0.0/0 [110/2]` via router0, which
  wins over router3's E2 default.
- router3 has its static default.

The same routes were seen over repeated deployments, after clearing every
OSPF process and after flapping the links in different orders.

## What Batfish does

batfish/batfish#6068: Batfish gives router0 two equal-cost
`O E2 0.0.0.0/0` routes, metric 1, via router1 (174.147.240.2) and via
router3 (100.64.3.2), and the device has neither. Two things cause this:

- Batfish lets router1's conditional `default-information originate`
  be satisfied by the OSPF default router1 learned from router0, so
  router1 originates a default that the device does not.
- Batfish installs another router's OSPF default on router0, which
  originates its own with `default-information originate`.

`test_main_rib_routes` on router0 fails for that reason; see
`validation/sickbay.yaml`. Batfish matches the device on router1,
router2 and router3.

The test checks the second behavior only. If Batfish stops router0
installing other routers' OSPF defaults, it passes whether or not
Batfish still originates a default on router1.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`. That VRF's static default (via
10.0.0.2) and its 10.0.0.0/24 are separate from the global table, where
the loopbacks 10.0.0.10-13 are, and play no part in OSPF.

`checks.yaml` checks that every link is up, that every adjacency is up
(each router has a loopback route that needs it), and that router1 and
router2 have a default route. router0's lack of a default route is the
result the lab records, so it is not a check.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_ospf_default_information_originate --collected-dir collected --snapshots-dir snapshots
```
