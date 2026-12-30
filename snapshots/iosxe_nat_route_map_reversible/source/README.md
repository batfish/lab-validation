# iosxe_nat_route_map_reversible

A Cisco IOS-XE router (CSR1000v 17.3.8a) accepts dynamic inside source
NAT selected by a route-map with the `reversible` keyword, and translates
the sources the route-map matches. The lab does not test what
`reversible` adds, connections opened from the outside.

```
ip nat inside source route-map NAT_RM pool NAT_POOL reversible
```

It is the lab for batfish/batfish#7137, which reports that Batfish does not
recognize this line ("This syntax is unrecognized", parser context
`ipnis_route_map`).

## Topology

```
r1 (FRR, AS 65001) -- csr1 (CSR1000v) -- r2 (FRR, AS 65002)
        203.0.113.0/24            10.1.2.0/24
  r1 .1, .11   Gi2 .2 (nat outside)   Gi3 .1 (nat inside)   r2 .10
```

csr1's NAT:

```
ip access-list standard NAT_SRC
 permit 10.1.2.0 0.0.0.255
route-map NAT_RM permit 10
 match ip address NAT_SRC
ip nat pool NAT_POOL 198.51.100.100 198.51.100.100 prefix-length 24
ip nat inside source route-map NAT_RM pool NAT_POOL reversible
```

r2 opens two eBGP sessions (multihop) to r1; r1 only listens, with
`bgp listen range 198.51.100.0/24` and `bgp listen range 10.0.0.0/8`.
r1 has a static route to 198.51.100.0/24 via csr1 and no route to r2's
real addresses.

| session | r2 source | r1 address   | NAT_RM matches | csr1 sends it from | result |
| ------- | --------- | ------------ | -------------- | ------------------ | ------ |
| 1       | 10.1.2.10 | 203.0.113.1  | yes            | 198.51.100.100     | up     |
| 2       | 10.2.2.2  | 203.0.113.11 | no             | 10.2.2.2           | down   |

csr1 does not translate the BGP NEXT_HOP attribute, so r2's outbound
route-map sets the next hop of the routes it sends to 198.51.100.100.
r2 advertises 10.20.1.0/24 and r1 advertises 192.0.2.1/32.

The listen range 10.0.0.0/8 matches no packet that reaches r1 on the
device. It is there for models that choose a session's listener by the
initiator's untranslated address before tracing its packets: with it, r1
is a candidate for both sessions, and whether each comes up depends on
the translation and on r1's route back alone.

## What the device does

csr1 accepts the line and keeps it in its running config
(`configs/csr1/`). It translates session 1's source 10.1.2.10 to the pool
address 198.51.100.100: r1 shows its peer as 198.51.100.100 (dynamic
neighbor) and the session Established, and r1 and r2 learn each other's
prefix over it. Session 2's source 10.2.2.2 is not matched by NAT_RM and is
forwarded untranslated; r1 has no route back to it, so session 2 stays
down by design (it has no check in `checks.yaml`).

`reversible` lets connections opened from the outside use the translations
the route-map creates. r1 never opens a connection here, so the lab does
not show that part of the keyword's effect; it shows that the line is
accepted and that the route-map NAT it configures translates.

## What Batfish should show

- `test_recognized_lines`: csr1's NAT line must not be reported as
  unrecognized (`validation/parse_warnings.yaml`).
- `test_main_rib_routes` and `test_bgp_rib_routes`: r1 should have
  10.20.1.0/24 via 198.51.100.100 and r2 should have 192.0.2.1/32 via
  203.0.113.1. A model without the NAT has neither session, and neither
  route. A model that translated every source would bring up session 2 as
  well.
