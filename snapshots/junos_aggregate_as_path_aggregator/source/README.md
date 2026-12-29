# junos_aggregate_as_path_aggregator

What Junos puts in the BGP AGGREGATOR attribute of an aggregate route,
whether a downstream router sees the value unchanged, and how the
aggregate-route option `as-path aggregator <AS> <address>` changes the
route as advertised.

AGGREGATOR (RFC 4271, section 5.1.7) is an optional transitive BGP
attribute that an aggregating router attaches to an aggregate: the AS and
router ID of the router that formed it. Junos attaches it to every
aggregate it advertises. `as-path aggregator` sets it to the given values.

Reference: batfish/batfish#1238 (Batfish does not support the aggregate
route `as-path aggregator` option).

## Topology

```
              ge-0/0/0 192.168.12.0/31 -- .1 ge-0/0/0  plain eBGP
agg (65001)   ge-0/0/1 192.168.12.2/31 -- .3 ge-0/0/1  agg uses local-as 65100      recv (65002)
              ge-0/0/2 192.168.12.4/31 -- .5 ge-0/0/2  from agg's instance VR1
   ge-0/0/3 192.168.15.0/31                              ge-0/0/3 192.168.23.0/31 -- far (65003)
        |                                                ge-0/0/4 192.168.24.0/31 -- ibgp (65002, iBGP)
   src (member AS 64512 of confederation 65010)
```

| node | AS                         | router ID                   |
| ---- | -------------------------- | --------------------------- |
| agg  | 65001                      | 192.0.2.1 (VR1: 192.0.2.11) |
| src  | 64512, confederation 65010 | 192.0.2.5                   |
| recv | 65002                      | 192.0.2.2                   |
| far  | 65003                      | 192.0.2.3                   |
| ibgp | 65002                      | 192.0.2.4                   |

## Aggregates

| aggregate       | made on  | option                              | contributors                                                                     | exported to recv over         |
| --------------- | -------- | ----------------------------------- | -------------------------------------------------------------------------------- | ----------------------------- |
| `10.0.0.0/8`    | agg      | `as-path aggregator 65500 10.0.0.1` | static `10.1.1.0/24`                                                             | plain session                 |
| `172.16.0.0/12` | agg      | none                                | static `172.16.1.0/24`                                                           | plain session                 |
| `198.20.0.0/15` | agg      | `as-path aggregator 65501 10.0.0.2` | BGP from src: `198.20.1.0/24` (AS path `65010`), `198.20.2.0/24` (`65010 65011`) | plain session                 |
| `100.64.0.0/16` | agg      | none                                | static `100.64.1.0/24`                                                           | `local-as 65100` session only |
| `100.65.0.0/16` | agg, VR1 | none                                | static `100.65.1.0/24` in VR1                                                    | VR1's session                 |
| `100.66.0.0/16` | src      | none                                | static `100.66.1.0/24`                                                           | (src exports it to agg)       |

src's second contributor gets its AS path from the static-route option
`as-path path 65011`. agg's export policies send only the aggregates
listed, so the contributors are not advertised. recv has no policy except
`next-hop self` toward ibgp. far and ibgp have none.

## Result (vJunos-router 25.4R1.12)

From `show route protocol bgp detail | display json` on each node:

| prefix          | recv AS path | AGGREGATOR         | far AS path     | ibgp AS path |
| --------------- | ------------ | ------------------ | --------------- | ------------ |
| `10.0.0.0/8`    | `65001 I`    | `65500 10.0.0.1`   | `65002 65001 I` | `65001 I`    |
| `172.16.0.0/12` | `65001 I`    | `65001 192.0.2.1`  | `65002 65001 I` | `65001 I`    |
| `198.20.0.0/15` | `65001 I`    | `65501 10.0.0.2`   | `65002 65001 I` | `65001 I`    |
| `100.64.0.0/16` | `65100 I`    | `65100 192.0.2.1`  | `65002 65100 I` | `65100 I`    |
| `100.65.0.0/16` | `65001 I`    | `65001 192.0.2.11` | `65002 65001 I` | `65001 I`    |

agg receives `100.66.0.0/16` from src with `AS path: 65010 I` and
`Aggregator: 65010 192.0.2.5`.

- `as-path aggregator` sets the AS and address that Junos sends.
- Without it, the AGGREGATOR is the AS the peer sees and the router ID
  of the instance that made the aggregate. Over the `local-as 65100`
  session it is 65100, not 65001. From VR1 it is VR1's router ID. From
  the confederation member it is the confederation ID 65010, not the
  member AS 64512.
- The value is the same two eBGP hops away (far) and over iBGP (ibgp).
- `198.20.0.0/15` has contributors with AS paths `65010` and
  `65010 65011`, but Junos advertises it with the AS path `65001 I`: the
  contributors' ASes are not carried, and the route has no
  ATOMIC_AGGREGATE (the device prints no `(Atomic)` flag). On agg,
  `show route protocol aggregate detail` (not among the collected
  commands) shows the aggregate itself with `AS path: I`. An aggregate
  without an `as-path` option, made from the same kind of contributors,
  would carry the contributors' ASes as an AS_SET. This lab does not
  include one, because lab-validation's Junos BGP route parser does not
  yet accept AS_SET segments or the `(Atomic)` flag.
- Junos policy has no match condition for AGGREGATOR: the list of `from`
  conditions has none, and no `policy-options` statement mentions it.
  So no import policy in the lab acts on it.

The result was the same on three fresh deploys. It also held after
clearing every session from either end, deactivating and reactivating
the aggregates and their contributors, and bringing the sessions up in
both orders.

agg also hides, as `Hidden reason: AS path loop`, the routes recv sends
back to it:

- on the `local-as 65100` session, every route whose path has agg's own
  AS: 10.0.0.0/8, 172.16.0.0/12, 198.20.0.0/15 and 100.65.0.0/16
  (`65002 65001 I  (Looped: 65001)`).
- on the plain session and in VR1, 100.64.0.0/16
  (`65002 65100 I  (Looped: 65100)`). Junos treats the `local-as` of
  agg's RECV-LOCAL-AS group as a local AS on agg's other sessions as
  well, including those of VR1, which configures no local-as.

## Batfish

Batfish ignores `as-path aggregator` (batfish/batfish#1238), and its
BGP routes have no AGGREGATOR attribute, which lab-validation does not
compare. That causes no difference in this lab. Batfish gives
198.20.0.0/15 the AS path the device sends (`65001` on recv and ibgp,
`65002 65001` on far) with or without the option, because Batfish puts
no contributor ASes in a Junos aggregate's AS path. With the option
deactivated, the device sends `65001 65010 {65011} I` instead, which
Batfish would not match. The AS paths of the local-as aggregate
100.64.0.0/16 (`65100`, `65002 65100`) also match on every node.

`test_main_rib_routes` and `test_bgp_rib_routes` fail on agg. Batfish
installs the six routes that agg hides as AS-path loops, because its
import check compares the path only with the receiving session's own
local AS. The four routes on the local-as session are
batfish/batfish#10420. The two copies of 100.64.0.0/16, rejected
because of another group's local-as, are
batfish/batfish#10742. Both tests are expected failures on agg in
`validation/sickbay.yaml`.

## Checks

`checks.yaml` waits for every BGP session (all are expected to be up),
for agg to have both BGP contributors of `198.20.0.0/15` and src's
aggregate, for each aggregate to be active where it is made, and for
recv, far and ibgp to have each of agg's aggregates.
