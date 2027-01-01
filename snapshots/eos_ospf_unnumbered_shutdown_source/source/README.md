# eos_ospf_unnumbered_shutdown_source

What Arista cEOS 4.37.1F does with an `ip address unnumbered` interface
whose source interface is shut down: it gives the interface no IPv4
address, and OSPF forms no adjacency over it. The lab is for
batfish/batfish#10976, which reports that Batfish gives such an interface
the source interface's address anyway.

```
leaf1 (Lo0 10.0.1.1) Et1 --- Et1 spine Et2 --- Et1 leaf2 (Lo0 10.0.2.1)
```

spine has two loopbacks and two leaf links, all OSPF point-to-point in
area 0:

- Loopback0 10.0.0.1/32 is `shutdown`. Ethernet1, to leaf1, is
  `ip address unnumbered Loopback0`.
- Loopback1 10.0.0.2/32 is up. Ethernet2, to leaf2, is
  `ip address unnumbered Loopback1`. spine's router ID is 10.0.0.2.

Each leaf's Ethernet1 is `ip address unnumbered Loopback0`, and the
leaf's Loopback0 is up.

What the devices show:

- On spine, `show ip interface brief` lists Ethernet1 as `unassigned`
  (address owner Lo0) and Ethernet2 as 10.0.0.2/32 (owner Lo1).
  `show ip interface Ethernet1` says `No Internet protocol address
assigned` and `IPv4 interface forwarding: disabled`, while the link is
  up/up.
- spine has one OSPF neighbor, leaf2 (FULL on Ethernet2). The adjacency
  spine Ethernet1 - leaf1 Ethernet1 stays down by design, and leaf1 has no
  OSPF neighbor.
- leaf1 has no OSPF route. leaf2 and spine have only each other's
  loopbacks. No node has 10.0.0.1/32, spine included.
- When Loopback0 is brought up, Ethernet1 takes 10.0.0.1 and the
  adjacency with leaf1 comes up; shut down again, Ethernet1 is
  `unassigned` again.

Batfish gives spine's Ethernet1 the address 10.0.0.1 and brings the
spine-leaf1 adjacency up, so `test_main_rib_routes` finds OSPF routes
over that link on all three nodes that the devices do not have. Those are
the expected failures in `validation/sickbay.yaml`.

`checks.yaml` checks that the four link ends are up, the addresses and
OSPF neighbors above on spine, the adjacency on leaf2, the routes over it,
and that the routes over the spine-leaf1 link are absent.

## Build

Built with `lab_builder` (see `infra/README.md`).
