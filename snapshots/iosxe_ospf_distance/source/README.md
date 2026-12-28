# iosxe_ospf_distance

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running OSPF process 1, for batfish/batfish#6065: the
`distance` command under `router ospf` sets the administrative distance
of the router's OSPF routes.

```text
  r1 Gi2 (.1) ------ 10.12.0.0/30, area 0 ------ Gi2 (.2) r2
  Lo0 10.0.0.1 (area 0)                          Lo0 10.0.0.2 (area 0)
  Lo1 10.1.1.1 (area 1)
  static 192.0.2.0/24 -> Null0                   static 198.51.100.0/24 -> Null0
```

The link is `ip ospf network point-to-point` with `ip ospf cost 10`.
r1's Loopback1 is in area 1, which makes r1 an ABR, so r2 learns
10.1.1.1/32 as an inter-area route. Each router redistributes its static
route (`redistribute static subnets`), so the other learns it as an
external type 2 route.

The static routes are classful networks (192.0.2.0/24 and
198.51.100.0/24 are class C). IOS-XE 17 redistributes subnets into OSPF
by default and drops the `subnets` keyword from the running config, which
shows only `redistribute static`. Batfish reads `redistribute static`
without `subnets` on IOS as redistributing classful networks only, so a
/32 static would be missing from Batfish's OSPF routes for a reason
other than the distance. A classful network keeps the lab to the one
behavior it is for.

| Router | `router ospf 1` distance command                           |
| ------ | ---------------------------------------------------------- |
| r1     | `distance ospf intra-area 111 inter-area 112 external 113` |
| r2     | `distance 108`                                             |

## What the devices do

`distance 108` on r2 sets the administrative distance of every OSPF
route r2 installs, of every type, to 108:

- `O 10.0.0.1/32 [108/11]`, `O IA 10.1.1.1/32 [108/11]` and
  `O E2 192.0.2.0/24 [108/20]`, via 10.12.0.1.

`distance ospf ...` on r1 sets the distance per route type:

- `O 10.0.0.2/32 [111/11]` (intra-area) and
  `O E2 198.51.100.0/24 [113/20]` (external), via 10.12.0.2. r1 has no
  inter-area route to show `inter-area 112` on: r2 is only in area 0.

## What Batfish does

batfish/batfish#6065: Batfish ignores both forms of the command, so it
gives every OSPF route on both routers the default distance, 110. It
accepts `distance 108` and reports it as not supported. Its grammar for
`distance ospf` takes the keywords only in the order `external`,
`inter-area`, `intra-area`, while IOS-XE prints them in the order
`intra-area`, `inter-area`, `external`, so r1's line is reported as
unrecognized syntax. Batfish has the same next hops and metrics as the
devices for every OSPF route. `test_main_rib_routes` on r1 and r2 fails on the `admin`
field of those routes; see `validation/sickbay.yaml`.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

`checks.yaml` checks that the link is up on both routers and that each
router has every OSPF route of the other, which needs the adjacency to
be full.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_ospf_distance --collected-dir collected --snapshots-dir snapshots
```
