# Junos Policy Default-Action Lab

Does `then default-action accept|reject` in a term with no terminal
action override the protocol default policy when the policy chain ends
undecided? Does a subroutine that sets `default-action` change its own
value, or the outcome of the calling chain? And is a term's
`from policy` subroutine evaluated when the term's other conditions do
not match? Companion to `junos_policy_subroutine_default` and
`junos_policy_expression`.

## Topology

Same as `junos_policy_subroutine_default`:

```
sender (AS 65001) --- dut (AS 65002) --- receiver (AS 65003)
```

## Method

One prefix per scenario. Import scenarios are 10.41.N.0/24 from
`sender`; the result is whether `dut` accepts the route. Export
scenarios are BGP routes 10.42.N.0/24 from `sender` and statics
10.62.N.0/24 on `dut`; the result is whether `dut` exports the route
to `receiver`. Both import and export use a single policy, so a
`next policy` ends the chain.

| Scenario | Prefix       | Term actions                                       |
| -------- | ------------ | -------------------------------------------------- |
| I1       | 10.41.1.0/24 | `default-action reject; next policy`               |
| I2       | 10.41.2.0/24 | `default-action accept; next policy` (control)     |
| I3       | 10.41.3.0/24 | `from policy SUB-DEFAULT-REJECT`, then next policy |
| I4       | 10.41.4.0/24 | `from policy SUB-DEFAULT-ACCEPT`, then next policy |
| E1       | 10.42.1.0/24 | BGP route, `default-action reject; next policy`    |
| E2       | 10.62.1.0/24 | static route, `default-action accept; next policy` |
| E3       | 10.42.3.0/24 | BGP route, `from policy SUB-DEFAULT-REJECT`        |
| E4       | 10.62.4.0/24 | static route, `from policy SUB-DEFAULT-ACCEPT`     |

`SUB-DEFAULT-REJECT` and `SUB-DEFAULT-ACCEPT` each have one term whose
only action is `default-action reject` or `default-action accept`. The
calling term tags the route `65002:1` if the subroutine is true and
`65002:0` otherwise. The scenarios without a subroutine come first in
each policy, so no other term's subroutine is evaluated for them.

`dut`'s import policy starts with a `PROBE` term whose route-filter
(10.99.0.0/16 exact) matches no route, and whose subroutine `SUB-MARK`
only adds `65002:77`.

## Results

Deployed 2026-12-10 on vJunos-router 25.4R1.12. All 7 checks passed.

| Scenario | Prefix       | Result   | Communities         |
| -------- | ------------ | -------- | ------------------- |
| I1       | 10.41.1.0/24 | rejected | `65002:77`          |
| I2       | 10.41.2.0/24 | accepted | `65002:77`          |
| I3       | 10.41.3.0/24 | rejected | `65002:0, 65002:77` |
| I4       | 10.41.4.0/24 | accepted | `65002:1, 65002:77` |
| E1       | 10.42.1.0/24 | rejected |                     |
| E2       | 10.62.1.0/24 | exported |                     |
| E3       | 10.42.3.0/24 | rejected |                     |
| E4       | 10.62.4.0/24 | exported | `65002:1`           |

Communities on rejected import routes are from
`show route hidden detail` on `dut`, which reports "Rejected by import
policy".

- `default-action` overrides the protocol default policy when the chain
  ends undecided, for both import and export, and for both BGP and
  static routes.
- A subroutine that sets `default-action` and ends without a terminal
  action evaluates to that action, and the setting carries to the end
  of the calling chain.
- A term's `from policy` subroutine is evaluated even when another
  condition in the term does not match, and its changes to the route
  are kept: every imported route carries `65002:77`. Its
  `default-action` applies too: `dut` also exports its direct routes,
  because `SUB-DEFAULT-ACCEPT` in the E4 term is evaluated for them.

## Batfish triage

Batfish converted `default-action` to the environment's default action,
which no Junos chain reads, and it evaluated `from policy` after the
term's other conditions, skipping it when one failed
(batfish/batfish#10576). Since batfish/batfish#10577, Batfish matches
the device on every scenario.
