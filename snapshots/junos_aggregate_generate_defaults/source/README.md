# junos_aggregate_generate_defaults

Shows which attributes Junos aggregate and generated routes inherit from
`routing-options aggregate defaults` and `routing-options generate
defaults` (batfish/batfish#11038). Juniper's documentation says of
`defaults` that its options "only set default attributes inherited by all
newly created aggregate routes".

## Topology

Two vJunos-router nodes, `r1` and `r2`, linked on `ge-0/0/0`
(10.1.1.0/24). `r2` has no routing: it only gives `r1`'s static route
10.3.1.0/24 a forwarding next hop, as a generated route's contributor
needs one. No routing protocol runs.

## Routes on r1

| Route         | Kind      | Set on the route | Contributor                |
| ------------- | --------- | ---------------- | -------------------------- |
| `10.2.0.0/16` | aggregate | nothing          | `10.2.1.0/24` discard      |
| `10.6.0.0/16` | aggregate | `tag 66`         | `10.6.1.0/24` discard      |
| `10.3.0.0/16` | generate  | nothing          | `10.3.1.0/24` via 10.1.1.2 |

with `aggregate defaults tag 77` and `generate defaults tag 88; discard`.

## What the device does

vJunos-router 25.4R1.12 (`show route`):

| Route         | Tag | Next hop |
| ------------- | --: | -------- |
| `10.2.0.0/16` |  77 | Reject   |
| `10.6.0.0/16` |  66 | Reject   |
| `10.3.0.0/16` |  88 | Discard  |

- An aggregate route takes `tag` from `aggregate defaults`, and a tag on
  the route itself overrides it.
- A generated route takes `tag` and `discard` from `generate defaults`:
  10.3.0.0/16 is Discard, not via its contributor's next hop 10.1.1.2.
- Junos has no `policy` under either `defaults` statement:
  `set routing-options aggregate defaults policy <name>` and
  `set routing-options generate defaults policy <name>` fail with
  `syntax error`, while `policy` on a single aggregate or generated route
  commits. The commit checks in `checks.yaml` record this, and the startup
  config has no such line.

The same results came from two deployments from scratch, after flapping
`r1`'s `ge-0/0/0` (which removes 10.3.0.0/16 until the link is back), and after
`restart routing`.

## Batfish

`test_main_rib_routes` on `r1` is an expected failure for
batfish/batfish#11038: Batfish gives 10.2.0.0/16 and 10.3.0.0/16 no tag,
and gives 10.3.0.0/16 its contributor's next hop 10.1.1.2 instead of
discard. 10.6.0.0/16, whose tag is on the route, matches the device.
