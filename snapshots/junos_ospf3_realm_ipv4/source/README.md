# junos_ospf3_realm_ipv4

Tests IPv4 routing over OSPFv3 with `protocols ospf3 realm ipv4-unicast`
(RFC 5838 address families) on Junos 25.4R1.12 (vJunos-router), for
batfish/batfish#8321.

## Topology

r1 and r2 are both Junos 25.4R1.12 (vJunos-router). Neither runs OSPFv2
or plain (IPv6) OSPFv3: the only routing protocol on either router is
the OSPFv3 ipv4-unicast realm.

| Node | lo0.0         | ge-0/0/0 (eth1) | ge-0/0/1 (eth2)                |
| ---- | ------------- | --------------- | ------------------------------ |
| r1   | 10.255.0.1/32 | 10.0.12.0/31    | unit 30, VLAN 30, 10.1.30.1/24 |
| r2   | 10.255.0.2/32 | 10.0.12.1/31    | no units                       |

The realm runs on ge-0/0/0.0 (`interface-type p2p`). lo0.0 is passive
on both routers. r1's ge-0/0/1.30 is passive too, in the form the issue
reports: `set protocols ospf3 realm ipv4-unicast area 0.0.0.0 interface
ge-0/0/3.30 passive`. ge-0/0/1 is wired to r2 only so that the link is
up. r2 has no unit on it.

Every interface has `family inet6` and no IPv6 address. OSPFv3 runs over
IPv6 link-local addresses, so it needs `family inet6`, and the lab has
no IPv6 routes to compare.

## Results

Junos commits the realm with no other OSPF configuration. The two routers
form a Full adjacency over link-local addresses
(`show ospf3 neighbor realm ipv4-unicast`) and install IPv4 routes in
inet.0 with protocol `OSPF3` and preference 10:

| Node | Prefix        | Next hop                 | Metric |
| ---- | ------------- | ------------------------ | ------ |
| r1   | 10.255.0.2/32 | 10.0.12.1 via ge-0/0/0.0 | 1      |
| r2   | 10.255.0.1/32 | 10.0.12.0 via ge-0/0/0.0 | 1      |
| r2   | 10.1.30.0/24  | 10.0.12.0 via ge-0/0/0.0 | 2      |

The next hop is the neighbor's IPv4 address on the link, not its
link-local address. `checks.yaml` checks that the three routes are present
and that r1's ge-0/0/1.30 is up.

Batfish does not parse `realm` under `protocols ospf3`
(batfish/batfish#8321). It drops the realm lines, so it runs no OSPF on
either router and has none of these routes. `test_main_rib_routes` is
sickbayed on r1 and r2 for that.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name junos_ospf3_realm_ipv4 --collected-dir collected --snapshots-dir snapshots
```
