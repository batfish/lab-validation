# eos_as_path_match_all_replacement

What route-map `set as-path match all replacement` does on Arista cEOS
4.36.0.1F, inbound and outbound, including toward a neighbor with
`local-as`. Batfish's support for this command is
batfish/batfish#8554.

r1 (AS 65000) is the router under test. a1, b1 and b2 are cEOS peers; see
`topology.clab.yml` for the links.

| Node | AS    | Session to r1                                                        | Role                                                       |
| ---- | ----- | -------------------------------------------------------------------- | ---------------------------------------------------------- |
| a1   | 65001 | eBGP, r1 route-map `A1_IN` in                                        | originates 10.1.0.0/24 - 10.1.6.0/24, prepends 65011 65012 |
| b1   | 65002 | eBGP, r1 route-map `OUT` out                                         | receives only                                              |
| b2   | 65003 | eBGP, r1 `local-as 65100 no-prepend replace-as`, route-map `OUT` out | receives only                                              |

Every route arrives at r1 with AS path `65001 65011 65012`. r1 rewrites it
per prefix:

| Prefix      | Clause on r1                     | r1's path         | b1's path               | b2's path               |
| ----------- | -------------------------------- | ----------------- | ----------------------- | ----------------------- |
| 10.1.0.0/24 | none (control)                   | 65001 65011 65012 | 65000 65001 65011 65012 | 65100 65001 65011 65012 |
| 10.1.1.0/24 | `OUT`: `replacement 65099`       | 65001 65011 65012 | 65000 65099             | 65100 65099             |
| 10.1.2.0/24 | `OUT`: `replacement 65098 65097` | 65001 65011 65012 | 65000 65098 65097       | 65100 65098 65097       |
| 10.1.3.0/24 | `OUT`: `replacement none`        | 65001 65011 65012 | 65000                   | 65100                   |
| 10.1.4.0/24 | `OUT`: `replacement auto`        | 65001 65011 65012 | 65000 65000             | 65100 65100             |
| 10.1.5.0/24 | `A1_IN`: `replacement 65077`     | 65077             | 65000 65077             | 65100 65077             |
| 10.1.6.0/24 | `A1_IN`: `replacement auto`      | 65001             | 65000 65001             | 65100 65001             |

What the device does:

- An explicit list replaces the whole path with that list; `none` empties it.
- `auto` outbound replaces the path with the session's local AS: the
  `router bgp` AS toward b1, and the `local-as` 65100 toward b2. The
  session's own prepend then adds that AS again.
- `auto` inbound replaces the path with the neighbor's AS (65001), not r1's.

The paths were the same across two deployments from scratch, a hard clear
of r1's sessions, a flap of the r1-a1 and r1-b1 links, and a soft refresh.

`checks.yaml` verifies r1's three sessions are established and that b1 and
b2 have all seven prefixes. Every session in the lab is meant to come up.

## Build

Built with `lab_builder` on an EC2 host (see `infra/README.md`).
