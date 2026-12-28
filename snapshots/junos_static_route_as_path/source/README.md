# junos_static_route_as_path

Two vJunos routers in eBGP. pe (AS 100) exports two discard static
routes to ce (AS 200). One of them sets the Junos static-route option
`as-path path`, which gives the route an AS path of its own. The lab
records the AS path ce receives for each route, and so whether, and
where, Junos puts the configured ASes in the path it advertises.

Reference: batfish/batfish#7001 (Batfish does not convert the
static-route `as-path` option).

## Topology

```
pe (AS 100) ge-0/0/0 10.0.1.0/31 -- ce (AS 200) ge-0/0/0 10.0.1.1/31
```

## Routes on pe

| prefix          | static route options                      |
| --------------- | ----------------------------------------- |
| `123.7.12.0/22` | `discard`, `as-path path "3333 111 1222"` |
| `10.100.2.0/24` | `discard` (control: no as-path)           |

pe's export policy `STATICS` accepts every static route and rejects the
rest. ce has no policy.

## What to look for

ce's `show route protocol bgp detail | display json` gives the AS path of
each route. If Junos uses the configured path, ce sees
`100 3333 111 1222` for `123.7.12.0/22` (pe's AS prepended to the
configured path). The control route shows `100` alone.

## Result (vJunos-router 25.4R1.12)

ce receives `123.7.12.0/22` with `AS path: 100 3333 111 1222 I` and
`10.100.2.0/24` with `AS path: 100 I`: Junos sends the configured path
with the local AS prepended, as for a route learned with that path. On
pe, `show route 123.7.12.0/22 detail` (not among the collected
commands) shows the static route itself with
`AS path: 3333 111 1222 I`. The result was the same on two fresh deploys
and after clearing the session, deactivating either side's BGP group, and
deactivating and reactivating the static route.

Batfish does not convert the option (batfish/batfish#7001) and gives
ce `100` for both routes, so ce's `test_bgp_rib_routes` is an expected
failure in `validation/sickbay.yaml`.

## Checks

`checks.yaml` waits for the eBGP session on both sides and for ce to
have both routes. Every session in the lab is expected to be up.
