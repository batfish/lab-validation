# iosxe_ospf_abr_backbone_transit

Five Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running OSPF process 1, for batfish/batfish#10616: an ABR
in the middle of area 0 must still pass on, inside area 0, the
inter-area (type 3 summary) routes that another ABR originates into
area 0.

```text
  |----------------- area 0 -----------------|---- area 1 ----|
  area0 --------- transit --------- abr1 ------------- lan1
  10.0.0.1     |   10.0.0.2         10.0.0.4          10.1.255.1
               |
               +--------- area2      (area 2)
                          10.2.255.1
```

| Link            | Subnet        | Area | Interfaces          |
| --------------- | ------------- | ---- | ------------------- |
| area0 - transit | 100.64.0.0/30 | 0    | Gi2 (.1) - Gi2 (.2) |
| transit - abr1  | 100.64.0.4/30 | 0    | Gi3 (.5) - Gi2 (.6) |
| abr1 - lan1     | 10.1.0.0/30   | 1    | Gi3 (.1) - Gi2 (.2) |
| transit - area2 | 10.2.0.0/30   | 2    | Gi4 (.1) - Gi2 (.2) |

Every link is `ip ospf network point-to-point` with `ip ospf cost 10`.
Each router's Loopback0 (the router ID, a /32 with cost 1) is in the
router's own area: area 0 for area0, transit and abr1, area 1 for lan1
and area 2 for area2.

`abr1` is the ABR for area 1. `transit` is in the middle of area 0 and
is also an ABR, because of its interface in area 2.

## What the devices do

The summary LSAs that `abr1` originates into area 0 for area 1's
prefixes (10.1.255.1/32 and 10.1.0.0/30) are flooded throughout area 0
(RFC 2328 section 13.3), through `transit`, which is an ABR. So `area0`
has both as `O IA` routes via `transit` (100.64.0.2), with metric 31 for
lan1's loopback and 30 for the area 1 link. `transit` being an ABR makes
no difference to that.

`area0` also has area2's prefixes as `O IA` routes, from summaries that
`transit` originates, and `lan1` and `area2` have the prefixes of the
other areas as `O IA` routes from their own ABR.

## What Batfish does

batfish/batfish#10616: Batfish's OSPF ABR only passes on inter-area
routes learned in an area to neighbors in a different area. `transit`
therefore does not pass abr1's area-0 summaries on to `area0`, and
`area0` has no route to 10.1.255.1/32 or 10.1.0.0/30.
`test_main_rib_routes` on `area0` fails for that reason; see
`validation/sickbay.yaml`.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

`checks.yaml` checks that every link is up and that each router has
routes that need every adjacency to be up, including area0's
inter-area route to 10.1.255.1/32.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_ospf_abr_backbone_transit --collected-dir collected --snapshots-dir snapshots
```
