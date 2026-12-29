# eos_local_proxy_arp

What Arista EOS does with `ip local-proxy-arp` on an SVI, for
batfish/batfish#6128. Batfish parses the command but does not model it
("This feature is not currently supported").

## Topology

```text
                     VLAN 10, 10.0.1.0/24
  h1 eth1 10.0.1.2 ---- Et1  sw  Et2 ---- Et1 h2 10.0.1.3
          10.0.1.4/32        Vlan10 10.0.1.1     Loopback1 10.9.9.9/32
                             ip local-proxy-arp  Loopback2 10.8.8.8/32
                             Et3 10.0.3.1 ------ Et2 h2 10.0.3.2
```

- sw (cEOS) is the device under test. Ethernet1 and Ethernet2 are access
  ports in VLAN 10, and Vlan10 has `ip local-proxy-arp` (and no
  `ip proxy-arp`). sw has two static routes:
  - `ip route 10.9.9.9/32 10.0.1.3`: back out Vlan10, the interface h1's
    ARP requests arrive on;
  - `ip route 10.8.8.8/32 10.0.3.2`: out Ethernet3, another interface.
- h2 (cEOS) owns 10.9.9.9 and 10.8.8.8 on loopbacks. EOS does not answer
  ARP received on Ethernet1 for a loopback address, so only sw can answer
  h1's ARP for them.
- h1 (FRR) has no gateway: it reaches both loopbacks by interface-only
  static routes (`ip route 10.9.9.9/32 eth1`), so it ARPs for each
  address itself on VLAN 10.
- h1 and h2 run two iBGP sessions (AS 65000): 10.0.1.2 to 10.9.9.9, and
  10.0.1.4 (a /32 second address on h1's eth1) to 10.8.8.8. h2 announces
  192.0.2.0/24 and h1 announces 198.51.100.0/24.

## What the device does

sw (cEOS 4.36.0.1F) answers h1's ARP request for 10.9.9.9 with its
Vlan10 MAC address. h1 sends the session's packets to sw, which routes
them back out Vlan10 to h2. The 10.9.9.9 session is Established, h1 has
192.0.2.0/24 via 10.9.9.9, and h2 has 198.51.100.0/24 via 10.0.1.2. With
`no ip local-proxy-arp` on Vlan10, h1's ARP for 10.9.9.9 fails and the
session goes down.

sw does not answer h1's ARP for 10.8.8.8, which it routes out Ethernet3:
local proxy ARP answers only for a target routed back out the interface
the request arrived on, and `ip proxy-arp`, which would answer for this
one, is not configured. h1's ARP entry for 10.8.8.8 stays incomplete, and
the 10.8.8.8 session stays down by design (Active on h1, Connect on h2).
It has no check in `checks.yaml`.

See `show/h1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` and
`show/h2/show_ip_bgp_neighbors_vrf_all_|_json.txt` for the session
states, and the main RIBs of h1 and h2 for the routes.

## What Batfish should show

h1's main and BGP RIBs should hold 192.0.2.0/24 via 10.9.9.9, and h2's
198.51.100.0/24 via 10.0.1.2. A model in which local proxy ARP is
ignored gives 10.9.9.9 no ARP owner on VLAN 10, so the session does not
come up and both routes are missing (`test_main_rib_routes` and
`test_bgp_rib_routes` on h1 and h2). A model that treats local proxy ARP
as plain proxy ARP also answers for 10.8.8.8, brings up the second
session, and gives h1 192.0.2.0/24 via 10.8.8.8 as well.

Links use MTU 1500 rather than containerlab's default 9500, so that the
FRR interface MTU matches what Batfish assumes.
