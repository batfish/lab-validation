# sros_prefix_list_two_types

What does Nokia SR OS do with a prefix-list that has one prefix under two match
types? Asked by batfish/batfish#11027.

An SR OS prefix-list keys its entries by prefix **and** match type
(`key "ip-prefix type"` in `nokia-conf-policy-options.yang`), so one prefix can
be configured twice, once per type. SR OS (SR-SIM 26.3.R1) accepts both entries
of each list below, keeps them as two entries, and matches a route that
either entry matches.

r2 imports every route from r1 through the policy `import-two`, whose entries
accept the routes that match `two`, `two-range` or `longer-only` (and r1's
system address), with `default-action reject`:

```
prefix-list "two" {
    prefix 10.0.0.0/8 type exact { }
    prefix 10.0.0.0/8 type longer { }
}
prefix-list "two-range" {
    prefix 172.16.0.0/12 type exact { }
    prefix 172.16.0.0/12 type range {
        start-length 16
        end-length 16
    }
}
prefix-list "longer-only" {
    prefix 198.51.100.0/24 type longer { }
}
```

r1 originates a blackhole static route for each candidate and advertises them
all. What r2 did with each:

| Prefix                                            | r2     | Matched by            |
| ------------------------------------------------- | ------ | --------------------- |
| 10.0.0.0/7, 11.0.0.0/8                            | reject | neither list          |
| 10.0.0.0/8                                        | accept | `two` exact or longer |
| 10.0.0.0/9, 10.1.0.0/16, 10.1.2.0/24, 10.1.2.3/32 | accept | `two` longer          |
| 172.0.0.0/8, 172.16.0.0/13, 172.16.0.0/24         | reject | neither list          |
| 172.16.0.0/12                                     | accept | `two-range` exact     |
| 172.16.0.0/16, 172.17.0.0/16                      | accept | `two-range` range     |
| 198.51.100.0/24, 198.51.100.128/25                | accept | `longer-only` longer  |

SR OS's `longer` also matches the prefix itself. `longer-only` has a single
entry, `198.51.100.0/24 type longer`, and no other list covers 198.51.100.0/24:
r2 accepts both 198.51.100.0/24 and 198.51.100.128/25 through it. So in `two`
the `exact` entry adds nothing. `two-range` is there because each of its
entries accepts prefixes that the other does not: dropping either one changes
what r2 accepts.

r2 keeps the routes it rejected in its BGP RIB as valid but unused paths. Its
route table has only the accepted ones. The cases of
`validation/routing_policy_matches.json` are r2's verdict on each route r1
advertised, through `import-two`.

## What the tests compare

- test_routing_policy_matches, test_bgp_rib_routes and test_main_rib_routes
  on r2 fail for batfish/batfish#11027: Batfish drops every entry of a prefix
  configured under two types, so `two` and `two-range` match nothing, and it
  rejects the eight routes of the 10.0.0.0/8 and 172.16.0.0/12 rows above.
  These are expected failures in `validation/sickbay.yaml`.
- The same three tests fail on 198.51.100.0/24 for batfish/batfish#11058:
  Batfish converts `type longer` to the lengths after the prefix's own
  (25-32 here), so it accepts 198.51.100.128/25 but rejects 198.51.100.0/24,
  which r2 accepts. test_routing_policy_matches prints
  `import-two 198.51.100.0/24: device PERMIT, Batfish DENY`. These are expected
  failures too.

## Topology

Two `nokia_srsim` nodes (SR-SIM 26.3.R1, type SR-1). The containerlab
endpoint `e1-1-c1-1` is SR OS port `1/1/c1/1`.

| Node | AS    | System  | Port     | Address      | Peer |
| ---- | ----- | ------- | -------- | ------------ | ---- |
| r1   | 65001 | 1.1.1.1 | 1/1/c1/1 | 192.0.2.0/31 | r2   |
| r2   | 65002 | 2.2.2.2 | 1/1/c1/1 | 192.0.2.1/31 | r1   |

r1 exports its static routes and system address, and imports everything.
r2 exports only its system address. The eBGP session is expected up.

SR-SIM needs a Nokia license: the topology's `license:` key points at it.
