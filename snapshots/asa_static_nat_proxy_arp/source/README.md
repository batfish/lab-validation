# asa_static_nat_proxy_arp

What a Cisco ASA does with ARP for the mapped address of a static NAT
that lies on the mapped interface's own subnet. For batfish/batfish#10682:
the ASA answers ARP for such an address (proxy ARP, on by default for
static NAT and turned off per rule with `no-proxy-arp`), so a router on
that subnet hands the ASA the traffic it sends to or via that address.
Batfish gives the address no ARP owner, so traffic a router sends via it
ends at the router and never reaches the ASA.

## Topology

```
r1 (FRR, AS 65001) -- asa1 (ASAv 9.5) -- r2 (FRR, AS 65002)
        203.0.113.0/24            10.1.2.0/24
  r1 .1, .11-.13   outside .2   inside .1   r2 .10, .11-.13
```

asa1 has two static object NATs on its outside interface:

```
object network WEB_SERVER
 host 10.1.2.31
 nat (inside,outside) static 203.0.113.5
object network DB_SERVER
 host 10.1.2.32
 nat (inside,outside) static 203.0.113.6 no-proxy-arp
```

Both mapped addresses are on the outside subnet 203.0.113.0/24, and
neither is configured on any interface.

r1 and r2 run three multihop eBGP sessions. Session i is between
203.0.113.1i on r1's outside interface and 10.1.2.1i on r2's inside
interface (secondary /32 addresses), and over it r2 sends only 10.20.i.0/24.
r1 has no route to 10.1.2.0/24 as a whole; the sessions differ only in
the next hop of r1's static route to r2's address:

| session | r1's route to r2's address          | next hop is                                         |
| ------- | ----------------------------------- | --------------------------------------------------- |
| 1       | `ip route 10.1.2.11/32 203.0.113.5` | mapped address of the WEB_SERVER static NAT         |
| 2       | `ip route 10.1.2.12/32 203.0.113.2` | asa1's outside interface address (control)          |
| 3       | `ip route 10.1.2.13/32 203.0.113.6` | mapped address of the DB_SERVER NAT, `no-proxy-arp` |

The packets of the sessions are not themselves translated: no session
address is a NAT object's host, and no host 10.1.2.31 or 10.1.2.32
exists. Both subnets are connected to asa1, its outside access-list
`OUTSIDE_IN` permits BGP from 203.0.113.0/24 to 10.1.2.0/24, and r2
reaches 203.0.113.0/24 via asa1 (10.1.2.1).

The sessions run between addresses on the connected subnets, not
between loopbacks, because asa1 ignores an ARP request whose sender
address is not on the subnet of the interface it arrives on. Linux uses
a packet's source address as the sender address of the ARP request the
packet triggers, so with loopback sources r1's ARP for any next hop on
asa1, its own address included, would go unanswered.

The secondary addresses are /32s rather than /24s because FRR 10.7's
zebra, when an interface has a second address in the same /24 at boot,
does not install the interface's connected route until the link flaps.

`terminal width 511` is the first line of asa1's startup config because
the console that loads it wraps lines longer than 80 characters.

## What the device does

asa1 (ASAv 9.5(2)204) answers r1's ARP request for 203.0.113.5 with the
MAC address of its outside interface, so r1 sends the packets of session
1 to asa1, which routes them to r2 on its connected inside subnet. Sessions 1 and 2 are established and
r1 learns 10.20.1.0/24 and 10.20.2.0/24. asa1 does not answer ARP for
203.0.113.6, so r1's ARP entry for it stays incomplete and session 3
stays down by design (it has no check in `checks.yaml`); r1 has no
10.20.3.0/24.

See `show/r1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt` for the
session states and `show/r1/vtysh_-c_'show_ip_route_vrf_all_json'.txt`
for r1's routes.

## What Batfish should show

r1's BGP and main RIBs should hold 10.20.1.0/24 from 10.1.2.11 and
10.20.2.0/24 from 10.1.2.12, and no 10.20.3.0/24. A model in which
203.0.113.5 has no ARP owner cannot establish session 1, which shows up
as a missing 10.20.1.0/24 on r1 in `test_main_rib_routes` and
`test_bgp_rib_routes`. A model that answers ARP for 203.0.113.6 too
establishes session 3 and adds 10.20.3.0/24.

lab-validation has no validator for ASA, so asa1's interface and RIB
tests are skipped; r1 and r2 are checked by the FRR validator.
