# iosxe_ospf_mtu_subnet_mismatch

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running OSPF process 1 in area 0, for batfish/batfish#5119:
an IP MTU mismatch and a subnet mask mismatch between two OSPF neighbors
on a broadcast link each keep the adjacency from forming.

```text
            Lo0 10.0.0.1
                 r1
   Gi2 .1/29     |      Gi3 .1/28
   ip mtu 1492   |
        |                  |
  10.12.12.0/29        10.13.13.0/28 (r1)
  MTU mismatch         10.13.13.0/29 (r3)
        |              subnet mismatch
   Gi2 .2/29               Gi2 .2/29
       r2 Gi3 .2 ---- 10.23.23.0/29 ---- Gi3 .3 r3
   Lo0 10.0.0.2          control           Lo0 10.0.0.3
```

Every interface is in area 0 (`network 10.0.0.0 0.255.255.255 area 0`)
and has OSPF's default network type on Ethernet, broadcast, and default
hello and dead intervals (10 and 40 seconds).

| Link  | Case            | What differs                                          |
| ----- | --------------- | ----------------------------------------------------- |
| r1-r2 | MTU mismatch    | r1 Gi2 has `ip mtu 1492`; r2 Gi2 has the default 1500 |
| r1-r3 | subnet mismatch | r1 Gi3 is 10.13.13.1/28; r3 Gi2 is 10.13.13.2/29      |
| r2-r3 | control         | nothing: the adjacency is full                        |

## What the devices do

- **MTU mismatch.** The neighbors exchange hellos and reach EXSTART, but
  each rejects the other's database description packets, which carry the
  sender's interface MTU (r1: "Nbr 10.0.0.2 has larger interface MTU";
  r2: "Nbr 10.0.0.1 has smaller interface MTU"). The neighbor cycles
  between EXSTART and DOWN ("Too many retransmissions") and never reaches
  FULL, so `show ip ospf neighbor` on r1 and r2 lists the other in
  EXSTART or DOWN, or not at all, depending on when it is run.
- **Subnet mismatch.** Each router drops the other's hellos because the
  network mask in them is not its own ("Mismatched hello parameters",
  mask 255.255.255.248 against 255.255.255.240), so neither lists the
  other as a neighbor.
- r1 therefore has no OSPF adjacency and no OSPF routes. r2 and r3 have
  only each other's routes: r2 has 10.0.0.3/32 and 10.13.13.0/29 (r3's
  side of the subnet-mismatch link) via 10.23.23.3, and r3 has 10.0.0.2/32
  and 10.12.12.0/29 via 10.23.23.2. Neither has a route to r1's
  Loopback0 or to 10.13.13.0/28.

This is the same across reboots, `clear ip ospf process` and flapping the
links in either order.

## What Batfish does

- **MTU mismatch** (batfish/batfish#5119). Batfish's OSPF session
  compatibility does not compare the neighbors' MTUs, and its IOS parser
  accepts `ip mtu` without applying it (r1 GigabitEthernet2 has MTU 1500
  in Batfish's model). `ospfSessionCompatibility` reports r1-r2 as
  `ESTABLISHED`, so Batfish has OSPF routes over it that the devices do
  not: r1 has 10.0.0.2/32, 10.0.0.3/32, 10.13.13.0/29 and 10.23.23.0/29
  via 10.12.12.2; r2 has 10.0.0.1/32 and 10.13.13.0/28 via 10.12.12.1;
  r3 has 10.0.0.1/32 and 10.13.13.0/28 via 10.23.23.2.
  `test_main_rib_routes` fails on r1, r2 and r3; see
  `validation/sickbay.yaml`.
- **Subnet mismatch.** Batfish matches the devices: on a broadcast link
  it brings up no session between interfaces whose prefixes differ, and
  `ospfSessionCompatibility` lists no r1-r3 session.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

`checks.yaml` checks that every link is up and that the r2-r3 adjacency
is full (r2 and r3 each have the other's Loopback0). The r1-r2 and r1-r3
adjacencies stay down by design, so no check asks for them, and the lab's
health check never reports r1 and r2 as converged.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_ospf_mtu_subnet_mismatch --collected-dir collected --snapshots-dir snapshots
```
