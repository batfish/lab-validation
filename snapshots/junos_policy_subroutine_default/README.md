# Junos Policy-Subroutine Default-Action Lab

When a policy subroutine (`from policy SUB`) ends without `accept` or
`reject`, what value does it return to the calling policy? Juniper
documents that the protocol's default policy decides: for BGP export it
accepts active BGP routes and rejects everything else; for BGP import it
accepts everything.

## Topology

```
sender (AS 65001) --- dut (AS 65002) --- receiver (AS 65003)
       ge-0/0/0  <->  ge-0/0/0
       10.0.12.0      10.0.12.1
                      ge-0/0/1  <->  ge-0/0/0
                      10.0.23.0      10.0.23.1
```

`sender` originates 10.40.1-3.0/24 (statics) to `dut`. `dut` has
statics 10.60.1-3.0/24 and exports both sets to `receiver`.

## Method

`SUB` on `dut` accepts `x.x.1.0/24`, rejects `x.x.2.0/24`, and has no
term for `x.x.3.0/24`, so `.3` falls through. `dut`'s import from
`sender` and export to `receiver` each start with a term
`from policy SUB` that tags the route and accepts; the next term tags
the route the other way and accepts.

| Community   | Meaning           |
| ----------- | ----------------- |
| `65002:101` | import: SUB true  |
| `65002:102` | import: SUB false |
| `65002:201` | export: SUB true  |
| `65002:202` | export: SUB false |

## Results

Deployed 2026-12-05 on vJunos-router 25.4R1.12. All 10 checks passed.
BGP routes on `receiver`:

| Prefix       | Protocol on dut | SUB result    | Communities            |
| ------------ | --------------- | ------------- | ---------------------- |
| 10.40.1.0/24 | BGP             | accept        | `65002:101, 65002:201` |
| 10.40.2.0/24 | BGP             | reject        | `65002:102, 65002:202` |
| 10.40.3.0/24 | BGP             | falls through | `65002:101, 65002:201` |
| 10.60.1.0/24 | static          | accept        | `65002:201`            |
| 10.60.2.0/24 | static          | reject        | `65002:202`            |
| 10.60.3.0/24 | static          | falls through | `65002:202`            |

A subroutine that falls through returns the protocol default policy's
result: true for BGP routes on import and export, false for static
routes on export.

## Batfish triage

`pytest lab_tests/test_labs.py --labname=junos_policy_subroutine_default`
passes, and Batfish's `bgpRib` communities match the device for every
prefix. Junos `from policy` converts to a `ConjunctionChain`, which
calls the environment's default policy when the subroutine falls
through.

Symbolic analysis disagrees. `TransferBDD`'s `ConjunctionChain` case
never evaluates the default policy, so `searchRoutePolicies` on `dut`'s
export policy to `receiver` reports that BGP route 10.40.3.0/24 gets
`65002:202`; concrete replay of that example gives `65002:201`.
