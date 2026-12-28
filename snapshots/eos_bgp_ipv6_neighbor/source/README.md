# eos_bgp_ipv6_neighbor

Two Arista cEOS routers peer with eBGP over IPv6: the only BGP neighbor
on each router is the other's global IPv6 address on the shared link
(`2001:db8:12::/64`). There is no IPv4 neighbor. The session is activated
for IPv4 unicast and IPv6 unicast, and each router originates its IPv4
and IPv6 loopback.

```
r1 (AS 65001) Ethernet1 --- Ethernet1 r2 (AS 65002)
  Lo0 1.1.1.1/32, 2001:db8::1/128       Lo0 2.2.2.2/32, 2001:db8::2/128
  10.0.0.0/31, 2001:db8:12::1/64        10.0.0.1/31, 2001:db8:12::2/64
```

## What the device does

- The session to the IPv6 neighbor comes up and negotiates both IPv4
  unicast and IPv6 unicast.
- Each router installs the other's IPv4 loopback as an eBGP route
  (`[200/0]`, EOS's default BGP distance) via the peer's IPv4 link
  address: r1 has `2.2.2.2/32 via 10.0.0.1`, r2 has `1.1.1.1/32 via
10.0.0.0`.
- IPv4 routes over an IPv6-transport session need an IPv4 next hop.
  EOS does not take one from the interface: without
  `neighbor <v6> local-v4-addr <v4>` the session still comes up, but
  EOS sends no IPv4 routes and `show bgp neighbors` counts them under
  "Outbound paths dropped: IPv4 local address not available". The
  configs therefore set `local-v4-addr` to each router's IPv4 link
  address.

The result was the same after redeploying, clearing the sessions,
flapping Ethernet1 and having either router open the session.

## What it tests

The IPv4 loopback routes in the main RIB and BGP RIB exist only because
of the IPv6 BGP neighbor. A model that drops IPv6 BGP neighbors
(batfish/batfish#8706) has no BGP session and none of these routes.

The IPv6 routes are not compared: lab-validation collects only IPv4
tables for EOS.
