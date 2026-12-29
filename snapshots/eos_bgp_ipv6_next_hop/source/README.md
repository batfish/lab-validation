# eos_bgp_ipv6_next_hop

Two Arista cEOS routers peer with eBGP over IPv6 and exchange IPv4 routes
with IPv6 next hops (RFC 5549). The link between them has only IPv6
addresses (`2001:db8:12::/64`); the only BGP neighbor on each router is the
other's global IPv6 address. Each router originates its IPv4 loopback in
IPv4 unicast with `neighbor <v6> next-hop address-family ipv6 originate`.

```
r1 (AS 65001) Ethernet1 --- Ethernet1 r2 (AS 65002)
  Lo0 1.1.1.1/32                        Lo0 2.2.2.2/32
  2001:db8:12::1/64                     2001:db8:12::2/64
```

## What the device does

- The session to the IPv6 neighbor comes up with IPv4 unicast negotiated.
- Each router installs the other's IPv4 loopback as an eBGP route
  (`[200/0]`) via the peer's global IPv6 address on Ethernet1: r1 has
  `2.2.2.2/32 via 2001:db8:12::2, Ethernet1`, r2 has
  `1.1.1.1/32 via 2001:db8:12::1, Ethernet1`. The BGP table shows the same
  IPv6 address as the route's next hop. Pings between the loopbacks succeed.
- `ip routing ipv6 interfaces` lets EOS route IPv4 through an interface with
  only an IPv6 address; EOS shows it in the running config in place of
  `ip routing`.
- Without `next-hop address-family ipv6 originate` the session still comes
  up, but EOS sends the neighbor no IPv4 routes and `show bgp neighbors`
  counts them under "Outbound paths dropped: IPv4 local address not
  available".

The result was the same after redeploying, clearing the session from
either side, flapping Ethernet1 on either router and having either router
open the session.

## What it tests

The IPv4 loopback routes in the main RIB and the BGP RIB exist only through
an IPv4-over-IPv6-next-hop BGP exchange (batfish/batfish#2926).
`validation/parse_warnings.yaml` also expects Batfish to recognize the
RFC 5549 lines both routers accepted.

The lab differs from `eos_ceos_bgp_unnumbered`, where the next hop is the
peer's IPv6 link-local address on an unnumbered interface, and from
`eos_bgp_ipv6_neighbor`, where `local-v4-addr` gives the IPv4 routes an
IPv4 next hop.
