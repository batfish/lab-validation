# junos_static_route_color

Two vJunos routers. dut (AS 200) has four discard static routes, some
configured with `color` or `color2`, and its BGP export policy to rx
(AS 300) accepts routes only by `from color` and `from color2`. The lab
records whether a policy's `from color` and `from color2` match the color
and color2 configured on a static route.

Reference: batfish/batfish#10488. `junos_policy_color` covers color and
color2 set by policy on BGP routes; this lab covers static routes.

## Topology

```
dut (AS 200) ge-0/0/0 10.0.1.0/31 -- rx (AS 300) ge-0/0/0 10.0.1.1/31
```

dut's static routes, all `discard`:

| prefix        | configured   | EXPORT term that matches |
| ------------- | ------------ | ------------------------ |
| 10.150.1.0/24 | `color 300`  | `color-300`              |
| 10.150.2.0/24 | `color2 400` | `color2-400`             |
| 10.150.3.0/24 | none         | `reject`                 |
| 10.150.4.0/24 | `color 500`  | `reject`                 |

dut's `EXPORT` (export to rx): `from color 300` accept, `from color2 400`
accept, then reject. rx accepts everything it receives.

## Findings (vJunos-router 25.4R1.12)

dut shows `Color: 300` on 10.150.1.0/24, `Color: /400` (color2) on
10.150.2.0/24 and `Color: 500` on 10.150.4.0/24 in `show route detail`.
dut advertises 10.150.1.0/24 and 10.150.2.0/24 to rx and no other route,
and rx has both with path `200`. So:

- `from color` matches the color configured on a static route, and
  `from color2` matches its color2.
- The match is on the value: the static with color 500 is not exported.
- A static with no color matches neither.

The result was the same across a fresh redeploy, a `clear bgp neighbor`,
a flap of rx's interface, deleting and re-adding the colored statics, and
bringing BGP up on dut only after rx was up.

## Sessions and checks

`checks.yaml` checks the one eBGP session, dut's four statics, and the two
routes rx learns. No session is down by design.

## Batfish

batfish/batfish#10488: Batfish does not parse a static route's `color` or
`color2` ("This syntax is unrecognized"), and its `from color` and
`from color2` see color 0 on every non-BGP route. Batfish exports no route
to rx, so rx's `test_main_rib_routes` and `test_bgp_rib_routes` are
expected failures.
