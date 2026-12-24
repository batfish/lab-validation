# eos_route_map_match_as

What route-map `match as <asn>` matches on Arista cEOS 4.36.0.1F. r1 (AS 65000)
and r2 (AS 65021 in confederation 65020) are the routers under test; the
other nodes are their cEOS peers. See `topology.clab.yml` for the links.

| Node | AS    | Session to r1                                | Originates                                                                                                                                                                             |
| ---- | ----- | -------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| p1   | 65001 | eBGP                                         | 10.1.0.0/24, 10.1.1.0/24 (prepends 65011), 10.1.2.0/24                                                                                                                                 |
| p2   | 65002 | eBGP                                         | 10.2.0.0/24                                                                                                                                                                            |
| p3   | 65003 | eBGP, r1 `local-as 65100`                    | 10.3.0.0/24                                                                                                                                                                            |
| p4   | 65004 | eBGP, r1 `local-as 65100`                    | 10.5.0.0/24                                                                                                                                                                            |
| i1   | 65000 | iBGP, r1 `next-hop-self`                     | 10.4.0.0/24, 10.4.1.0/24 (prepends 65031)                                                                                                                                              |
| p6   | 65006 | eBGP, r1 `bgp listen range`                  | 10.6.0.0/24                                                                                                                                                                            |
| p7   | 65007 | eBGP, unnumbered (`neighbor interface`)      | 10.7.0.0/24                                                                                                                                                                            |
| p8   | 65008 | eBGP in r1 VRF V, which has `local-as 65200` | 10.8.0.0/24                                                                                                                                                                            |
| i2   | 65200 | iBGP in r1 VRF V, r1 `next-hop-self`         | 10.9.0.0/24                                                                                                                                                                            |
| r1   | 65000 |                                              | 10.255.0.1/32 (`network`), 10.255.1.1/32 (`network route-map`), 10.255.2.0/24 (`redistribute static route-map`), 10.1.0.0/16 (`aggregate-address`), 10.255.8.1/32 (`network` in VRF V) |

r2's peers:

| Node | AS    | Session to r2                          | Originates                 |
| ---- | ----- | -------------------------------------- | -------------------------- |
| c1   | 65022 | confederation eBGP, r2 `next-hop-self` | 10.22.0.0/24               |
| x1   | 65023 | eBGP to confederation 65020            | 10.23.0.0/24               |
| r2   | 65021 |                                        | 10.255.20.1/32 (`network`) |

r1's inbound map from p1 prepends 65019 to 10.1.2.0/24.

Each route-map is a sequence of permit clauses with one `match as`
each, then a clause with no match. Every clause sets a distinct local
preference (inbound) or MED (outbound, `network`, `redistribute`), so the
value on the route shows which clause matched. Clauses that should not
match come first.

Results:

| Where                     | `match as N` matches when N is                         | Evidence                                                                                                            |
| ------------------------- | ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------- |
| inbound                   | the session's remote AS                                | r1: p1 routes LP 101 (not 111 for 65011); p3 route LP 103 (not 140 for 65100); i1 routes LP 120 (not 131 for 65031) |
| outbound, learned route   | the AS of the neighbor it was learned from             | p2: p1 routes MED 201, including 10.1.2.0/24 whose path starts with 65019; p3 route MED 203; i1 routes MED 200      |
| outbound, iBGP-learned    | the `router bgp` AS, even toward a `local-as` neighbor | p3: 10.4.0.0/24 and 10.4.1.0/24 MED 300 (not 310); p4: MED 500                                                      |
| outbound, local route     | the session's local AS only                            | p3: 310 (`local-as` 65100); p4: 510, not 500 for 65000, which p4 checks first; p2: 200; i1: 400                     |
| `network`, `redistribute` | never                                                  | r1: 10.255.1.1/32 and 10.255.2.0/24 MED 20, from the clause with no match                                           |

Dynamic (p6) and unnumbered (p7) neighbors behave like static ones:
r1 gives their routes LP 106 and 107, p2 receives them with MED 206 and
207, and r1's local routes reach them with MED 600 and 700. The
aggregate 10.1.0.0/16 is a local route: MED 200 to p2, 310 to p3, 400
to i1.

In VRF V, the VRF's `local-as 65200` takes the place of the `router bgp`
AS. r1 gives i2's route LP 120 (65200, not 190 for 65000), and p8
receives it with MED 820 (65200, not 800 for 65000, which V_P8_OUT
checks first). The VRF's local route reaches p8 with MED 820 and i2
with 920.

In the confederation, members are matched by their member AS:

| Route on r2          | To  | MED | Matched                                                                                  |
| -------------------- | --- | --- | ---------------------------------------------------------------------------------------- |
| from c1, LP 122      | x1  | 322 | 65022, c1's member AS                                                                    |
| from x1, LP 123      | c1  | 223 | 65023                                                                                    |
| local 10.255.20.1/32 | x1  | 320 | 65020, the confederation ID, not 321 for r2's member AS 65021, which X1_OUT checks first |
| local 10.255.20.1/32 | c1  | 221 | 65021, r2's member AS, not 220 for 65020, which C1_OUT checks first                      |

The AS of the neighbor the route is sent to never matters: p2's MED-202
clause and p3's MED-303 clause never match.

`checks.yaml` verifies the sessions are established and that the receivers
have the routes the results depend on.

## Build

Built with `lab_builder` on an EC2 host (see `infra/README.md`).
