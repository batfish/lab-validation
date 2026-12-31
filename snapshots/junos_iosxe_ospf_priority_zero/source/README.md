# junos_iosxe_ospf_priority_zero

One Junos router (containerlab `juniper_vjunosrouter`, vJunos-router
25.4R1.12) and one Cisco IOS-XE router (containerlab `cisco_csr1000v`,
CSR1000v 17.03.08a) running OSPF area 0 over two broadcast links, for
batfish/batfish#6337: OSPF interfaces with priority 0 on both ends of a
broadcast link.

```text
        lo0 10.255.0.1/32                    Loopback0 10.255.0.2/32
               j1                                     c1
   ge-0/0/0 .1 ---- 10.0.12.0/24, priority 0 ---- .2 GigabitEthernet2
   ge-0/0/1 .1 ---- 10.0.21.0/24, priority 1 ---- .2 GigabitEthernet3
```

Both links have OSPF's default network type on Ethernet, broadcast, and
cost 10 on both ends. Each loopback is a passive OSPF interface.

| Link           | Case       | Configuration                             |
| -------------- | ---------- | ----------------------------------------- |
| ge-0/0/0 - Gi2 | priority 0 | j1 `priority 0;`, c1 `ip ospf priority 0` |
| ge-0/0/1 - Gi3 | control    | default priority (1) on both ends         |

## What the devices do

A router with priority 0 is not eligible to become the designated router
(DR) or backup designated router (BDR) of a broadcast network. With
priority 0 on both ends of 10.0.12.0/24, no router on it is eligible,
so it has no DR. OSPF routers on a broadcast network form full
adjacencies only with its DR and BDR, so j1 and c1 see each other's
hellos and stay in 2-Way there, and never exchange their databases over
that link. Each router describes 10.0.12.0/24 as a stub network in its
router LSA, and no transit link over it.

The routes between the loopbacks therefore use only the control link:
see the collected `show ip route` of c1 and `show route` of j1, and
`show ip ospf neighbor` / `show ospf neighbor` for the neighbor states.

The same was seen across fresh deploys, `clear ip ospf process` on c1,
`clear ospf neighbor all` on j1, and taking both links down and bringing
them back up in either order.

## What Batfish does

Batfish (batfish/batfish#6337) does not take the OSPF priority into
account: it brings up an OSPF adjacency on 10.0.12.0/24 as on the control
link, and has each loopback route over both links at equal cost. c1 has
10.255.0.1/32 via 10.0.12.1 (GigabitEthernet2) as well as via 10.0.21.1,
and j1 has 10.255.0.2/32 via 10.0.12.2 (ge-0/0/0.0) as well as via
10.0.21.2. `test_main_rib_routes` fails on both nodes; see
`validation/sickbay.yaml`.

`test_igp_adjacencies` passes on c1 although Batfish has an OSPF edge over
10.0.12.0/24, because the IOS-XE validator does not compare a neighbor in
2WAY/DROTHER (two DROTHERs on a segment that has a DR stay in 2-Way, and
Batfish has an edge between them). It is skipped on j1: Junos OSPF
neighbors are not compared.

## Startup configs

`configs/j1.cfg` is Junos curly-brace config, `configs/c1.cfg` IOS CLI.
vrnetlab adds the management configuration to each (on c1, the
`clab-mgmt` VRF on GigabitEthernet1).

`checks.yaml` checks that all four interfaces are up and that each router
has the other's loopback over OSPF, which needs the control adjacency. The
priority-0 neighbors stay in 2-Way by design, so no check asks for them,
and the lab's health check may not report them as converged.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml --timeout 900
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name junos_iosxe_ospf_priority_zero --collected-dir collected --snapshots-dir snapshots
```
