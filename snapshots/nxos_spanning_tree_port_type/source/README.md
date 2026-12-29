# nxos_spanning_tree_port_type

Shows how Cisco NX-OS 10.3(9) (N9Kv) runs a switchport under each
`spanning-tree port type`: `edge`, `edge trunk`, `network` and `normal`
(batfish/batfish#5632).

## Topology

sw1 (Cisco NX-OS 10.3(9), N9Kv) is the switch under test. h1 (FRR
10.7.1) is on the other end of each of its four links, as a host: it
runs no bridge and sends no BPDUs. Its config names each interface,
with a description, so that Batfish knows them. Links use the Linux
default MTU of 1500 rather than containerlab's 9500.

| sw1 port    | Mode   | Spanning-tree configuration                                                                   | h1   |
| ----------- | ------ | --------------------------------------------------------------------------------------------- | ---- |
| Ethernet1/1 | access | `port type edge`, `bpdufilter enable`, `bpduguard disable`, `guard loop`, `port-priority 224` | eth1 |
| Ethernet1/2 | trunk  | `port type edge trunk`, `bpduguard enable`, `guard root`                                      | eth2 |
| Ethernet1/3 | access | `port type network`                                                                           | eth3 |
| Ethernet1/4 | access | `port type normal`                                                                            | eth4 |

This is the interface configuration of the issue. sw1's Ethernet ports
are switchports by default, so the config does not say `switchport`. It
has `no logging console`: NX-OS logs the root guard and bridge
assurance messages at severity 2, which it prints on the console by
default, and the startup config is entered on that console.

## Results

`show spanning-tree` on sw1 (VLAN 1, rapid PVST+, sw1 the root):

| Port        | Role | State | Type                  |
| ----------- | ---- | ----- | --------------------- |
| Ethernet1/1 | Desg | FWD   | `Edge P2p`            |
| Ethernet1/2 | Desg | FWD   | `Edge P2p`            |
| Ethernet1/3 | Desg | BKN\* | `Network P2p *BA_Inc` |
| Ethernet1/4 | Desg | FWD   | `P2p`                 |

- `port type edge` and `port type edge trunk` both make the port an edge
  port: an access port and a trunk. `show spanning-tree detail` says
  "The port type is edge" for Ethernet1/1 and "The port type is edge by
  port type edge trunk configuration" for Ethernet1/2, and lists the BPDU
  filter, BPDU guard, loop guard and root guard each port has.
- `port type network` turns on bridge assurance on the port (it is on
  globally by default). h1 sends no BPDUs, so sw1 blocks Ethernet1/3 as
  bridge-assurance inconsistent (`BKN*`, `*BA_Inc`). That is what NX-OS
  does with a network port facing a host, every time.
- `port type normal` is the default and is not an edge port.

lab-validation compares the edge ports with Batfish's
`Spanning_Tree_Portfast` in `test_interface_properties`: a port is
portfast in Batfish where NX-OS lists it as `Edge`. Batfish has no
property for the network and normal port types, the BPDU filter or
guard, or loop and root guard. Those are in the collected
`show spanning-tree detail` for reading, and no test compares them.

Batfish reports `Spanning_Tree_Portfast` false on all four ports:
it ignores spanning-tree interface configuration on NX-OS. So
`test_interface_properties` fails on sw1 for Ethernet1/1 and
Ethernet1/2, and is an expected failure for batfish/batfish#5632.

`checks.yaml` checks that each of the four links is up on both ends,
and that sw1's `show spanning-tree` gives each port the Type in the
table above, which holds only when sw1 has its startup config. No
routing protocol runs.
