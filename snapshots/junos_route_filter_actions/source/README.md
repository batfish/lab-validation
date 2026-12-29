# Junos route-filter and prefix-list-filter actions

This lab shows how Junos evaluates a policy term that has several
`route-filter` and `prefix-list-filter` statements in its `from`, some of
which carry their own actions (`route-filter <prefix> <match-type>
<actions>`). It answers the questions in batfish/batfish#2972.

## Topology

```
sender (AS 65001) --- dut (AS 65002)
   ge-0/0/0 10.0.12.0/31   ge-0/0/0 10.0.12.1/31
```

Both nodes are vJunos-router 25.4R1.12. `sender` originates static discard
routes and advertises them over eBGP. `dut` imports them through the chain
`[ RFA-CASE1 ... RFA-CASE8 RFA-TWO-ACTIONS RFA-FINAL ]`. Each `RFA-CASEn`
policy has one term, whose `then` sets local-preference `1n0`, except
`RFA-CASE5`'s, which sets MED 50. A route that
no case policy accepts or rejects reaches `RFA-FINAL`, which sets MED 999
and accepts it. A route that the chain rejects is hidden on `dut`. The five
rejected routes have no check in `checks.yaml`, because they are absent from
the RIB by design.

Each case has a policy of its own, so each policy has at most one filter
with an action. `RFA-TWO-ACTIONS` is the exception: it has two terms, each
with one filter that has an action.

## What the device does

| Policy          | `from`                                                                                                         | Route         | dut                        |
| --------------- | -------------------------------------------------------------------------------------------------------------- | ------------- | -------------------------- |
| RFA-CASE1       | `route-filter 10.1.0.0/16 orlonger reject`, `route-filter 10.1.1.0/24 orlonger`                                | 10.1.1.0/24   | accepted, LP 110           |
|                 |                                                                                                                | 10.1.2.0/24   | rejected                   |
| RFA-CASE2       | `route-filter 10.2.0.0/16 orlonger`, `route-filter 10.2.1.0/24 orlonger reject`                                | 10.2.1.0/24   | rejected                   |
|                 |                                                                                                                | 10.2.2.0/24   | accepted, LP 120           |
| RFA-CASE3       | `protocol static`, `route-filter 10.3.0.0/16 orlonger reject`                                                  | 10.3.1.0/24   | RFA-FINAL: LP 100, MED 999 |
| RFA-CASE4       | `route-filter 10.4.0.0/16 orlonger accept`                                                                     | 10.4.1.0/24   | accepted, LP 100           |
| RFA-CASE5       | `route-filter 10.5.0.0/16 orlonger local-preference 150`                                                       | 10.5.1.0/24   | LP 150 and MED 50          |
| RFA-CASE6       | `prefix-list-filter PL6 orlonger reject` (10.6.0.0/16), `route-filter 10.6.1.0/24 orlonger`                    | 10.6.1.0/24   | accepted, LP 160           |
|                 |                                                                                                                | 10.6.2.0/24   | rejected                   |
| RFA-CASE7       | `prefix-list-filter PL7 orlonger` (10.7.1.0/24), `route-filter 10.7.0.0/16 orlonger reject`                    | 10.7.1.0/24   | accepted, LP 170           |
|                 |                                                                                                                | 10.7.2.0/24   | rejected                   |
| RFA-CASE8       | `route-filter 10.8.0.0/16 orlonger`, `route-filter 10.8.1.0/24 exact`                                          | 10.8.1.0/24   | accepted, LP 180           |
|                 |                                                                                                                | 10.8.1.128/25 | RFA-FINAL: LP 100, MED 999 |
|                 |                                                                                                                | 10.8.2.0/24   | accepted, LP 180           |
| RFA-TWO-ACTIONS | term A `route-filter 10.10.1.0/24 exact reject`, term B `route-filter 10.10.2.0/24 exact local-preference 200` | 10.10.1.0/24  | rejected                   |
|                 |                                                                                                                | 10.10.2.0/24  | accepted, LP 200           |
| none            |                                                                                                                | 10.9.1.0/24   | RFA-FINAL: LP 100, MED 999 |

From these results:

- The term's `route-filter` and `prefix-list-filter` statements form one
  longest-match lookup (RFA-CASE1, RFA-CASE2, RFA-CASE6, RFA-CASE7). Only the action of the
  most specific matching filter applies. A shorter filter's `reject` does
  not apply to a route that a longer filter without an action covers. That
  route gets the term's `then` instead.
- If the most specific filter's match type fails, the lookup does not fall
  back to a shorter filter (RFA-CASE8, 10.8.1.128/25).
- A filter's action applies only when the term's other `from` conditions
  also match (RFA-CASE3). Otherwise the term does not match, and evaluation goes
  on to the next term or policy.
- A filter's flow-control action replaces the term's `then` (RFA-CASE4: the
  route is accepted without the term's local-preference 140).
- A filter with only a modifier applies it, and then the term's `then`
  runs too (RFA-CASE5: local-preference 150 from the filter, MED 50 and accept
  from the term).
- Filters with actions in two terms of one policy act independently
  (RFA-TWO-ACTIONS).

## Tests

The main-RIB and BGP-RIB tests compare dut's routes, local-preference and
MED with Batfish's. The routes are the same each time the lab is brought up
and after the session is cleared, the interface is flapped, and the routes
are re-advertised in reverse order.

`validation/parse_warnings.yaml` asks Batfish to recognize dut's
`prefix-list-filter PL6 orlonger reject` line.

On Batfish's master of December 2026, these three tests are expected
failures on dut (batfish/batfish#2972). Batfish differs from the device on
eight routes:

| Route         | dut             | Batfish         |
| ------------- | --------------- | --------------- |
| 10.1.1.0/24   | LP 110          | rejected        |
| 10.3.1.0/24   | LP 100, MED 999 | rejected        |
| 10.5.1.0/24   | LP 150, MED 50  | LP 150, MED 999 |
| 10.6.2.0/24   | rejected        | LP 100, MED 999 |
| 10.7.1.0/24   | LP 170          | rejected        |
| 10.8.1.128/25 | LP 100, MED 999 | LP 180          |
| 10.10.1.0/24  | rejected        | LP 100, MED 999 |
| 10.10.2.0/24  | LP 200          | rejected        |

Batfish applies a filter's action before, and apart from, the term's other
conditions and its longest-match lookup. After a filter's modifier it does
not run the term's `then`. It reports `prefix-list-filter` actions as
unrecognized syntax. When two terms of one policy have filters with actions,
both terms test the last one's filter (batfish/batfish#10738, which
accounts for 10.10.1.0/24 and 10.10.2.0/24).
