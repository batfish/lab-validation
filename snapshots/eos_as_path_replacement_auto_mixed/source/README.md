# eos_as_path_replacement_auto_mixed

What route-map `set as-path match all replacement` does on Arista cEOS
4.36.0.1F when `auto` is mixed with AS numbers in the replacement list,
inbound and outbound. Batfish's support for this command is
batfish/batfish#8554. `eos_as_path_match_all_replacement` covers `auto`
alone, lists of AS numbers, and `none`.

r1 (AS 65000) is the router under test. a1 and b1 are cEOS peers; see
`topology.clab.yml` for the links.

| Node | AS    | Session to r1                   | Role                                                       |
| ---- | ----- | ------------------------------- | ---------------------------------------------------------- |
| a1   | 65001 | eBGP, r1 route-map `A1_IN` in   | originates 10.1.0.0/24 - 10.1.6.0/24, prepends 65011 65012 |
| b1   | 65002 | eBGP, r1 route-map `B1_OUT` out | receives only                                              |

Every route arrives at r1 with AS path `65001 65011 65012`. r1 rewrites it
per prefix:

| Prefix      | Clause on r1                       | r1's path         | b1's path               |
| ----------- | ---------------------------------- | ----------------- | ----------------------- |
| 10.1.0.0/24 | none (control)                     | 65001 65011 65012 | 65000 65001 65011 65012 |
| 10.1.1.0/24 | `A1_IN`: `replacement auto 65099`  | 65001 65099       | 65000 65001 65099       |
| 10.1.2.0/24 | `A1_IN`: `replacement 65099 auto`  | 65099 65001       | 65000 65099 65001       |
| 10.1.3.0/24 | `A1_IN`: `replacement auto auto`   | 65001 65001       | 65000 65001 65001       |
| 10.1.4.0/24 | `B1_OUT`: `replacement auto 65099` | 65001 65011 65012 | 65000 65000 65099       |
| 10.1.5.0/24 | `B1_OUT`: `replacement 65099 auto` | 65001 65011 65012 | 65000 65099 65000       |
| 10.1.6.0/24 | `B1_OUT`: `replacement auto auto`  | 65001 65011 65012 | 65000 65000 65000       |

What the device does:

- EOS accepts `auto` mixed with AS numbers, in any position and more than
  once, and `show running-config` keeps the line as entered.
- The whole path is replaced by the list, with each `auto` replaced in place.
- Inbound, `auto` is the neighbor's AS (65001). Outbound, it is r1's AS
  (65000), and the eBGP prepend then adds 65000 at the front.
- The CLI rejects `auto none` (`% Invalid input`). The lab does not
  configure it.

The paths were the same across two deployments from scratch, a hard and a
soft clear of r1's sessions, a flap of both r1 links (b1's brought back
first), and bringing up r1's session to b1 before its session to a1.

`checks.yaml` verifies r1's two sessions are established and that r1 and
b1 have all seven prefixes. Every session in the lab is meant to come up.

## Build

Built with `lab_builder` on an EC2 host (see `infra/README.md`).
