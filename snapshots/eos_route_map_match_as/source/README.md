# eos_route_map_match_as

What route-map `match as <asn>` matches on Arista cEOS 4.36.0.1F. r1 (AS 65000)
is the router under test; p1-p4 and i1 are cEOS peers. See `topology.clab.yml`
for the links.

| Node | AS    | Session to r1             | Originates                                                                                                      |
| ---- | ----- | ------------------------- | --------------------------------------------------------------------------------------------------------------- |
| p1   | 65001 | eBGP                      | 10.1.0.0/24, 10.1.1.0/24 (prepends 65011), 10.1.2.0/24                                                          |
| p2   | 65002 | eBGP                      | 10.2.0.0/24                                                                                                     |
| p3   | 65003 | eBGP, r1 `local-as 65100` | 10.3.0.0/24                                                                                                     |
| p4   | 65004 | eBGP, r1 `local-as 65100` | 10.5.0.0/24                                                                                                     |
| i1   | 65000 | iBGP, r1 `next-hop-self`  | 10.4.0.0/24, 10.4.1.0/24 (prepends 65031)                                                                       |
| r1   | 65000 |                           | 10.255.0.1/32 (`network`), 10.255.1.1/32 (`network route-map`), 10.255.2.0/24 (`redistribute static route-map`) |

r1's inbound map from p1 prepends 65019 to 10.1.2.0/24.

Each of r1's route-maps is a sequence of permit clauses with one `match as`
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

The AS of the neighbor the route is sent to never matters: p2's MED-202
clause and p3's MED-303 clause never match.

`checks.yaml` verifies r1's sessions are established and that each receiver
has 10.1.2.0/24.

## Build

Built with `lab_builder` on an EC2 host (see `infra/README.md`).
