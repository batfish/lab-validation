# eos_ospf_unnumbered_ebgp_multihop

Multihop EBGP between loopbacks over links with
`ip address unnumbered Loopback0`. `eos_ospf_unnumbered` compares the OSPF
routes of the same topology; this lab also compares what crosses the links: BGP
sessions and pings.

```
leaf1 (AS 65001) ---[Et1  Et1]--- spine (AS 65000) ---[Et2  Et1]--- leaf2 (AS 65002)
Lo0 10.0.1.1                      Lo0 10.0.0.1                      Lo0 10.0.2.1
                                  Lo1 10.1.0.1
```

OSPF carries the Loopback0 addresses. The three nodes have a full mesh of EBGP
sessions between them, with `ebgp-multihop 3`, so the session between the leaves
crosses the spine. The spine advertises its Loopback1 in BGP only.

The leaves advertise nothing. `show ip route` prints the resolved next hop of a
BGP route, and Batfish's main RIB holds the BGP next hop. The two would differ
for a route that one leaf learns from the other.

## What the device does

On cEOS 4.37.1F all six BGP peers are Established and every ping in
`show/connectivity.yaml` gets 5 replies of 5. The traceroute from leaf1 to
leaf2 goes through the spine.

A node answers ARP on an unnumbered interface for the address the interface
borrows. In `show/leaf1/show_ip_arp.txt`, 10.0.0.1, the spine's Loopback0, has
the MAC address of the spine's Ethernet1. Proxy ARP is off.
