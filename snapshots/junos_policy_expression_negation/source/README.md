# Junos Policy-Expression Negation Lab

How does Junos evaluate the NOT operator `!` in a `from policy` policy
expression (batfish/batfish#5631)? Companion to `junos_policy_expression`,
which covers `||`, `&&` and the list form `[ X Y ]`.

## Topology

```
sender (AS 65001) --- dut (AS 65002) --- receiver (AS 65003)
```

`sender` originates 10.40.1.0/24, 10.40.2.0/24 and 10.40.3.0/24
(statics) to `dut`, which sends them on to `receiver`.

## Method

On `dut`, policy `P1` accepts 10.40.1.0/24, rejects 10.40.2.0/24 and has
no terminal action for 10.40.3.0/24. `T` accepts and `F` rejects
everything. `X` is `P1` with a first term that adds community
`65002:351`.

`dut`'s import from `sender` is a chain with one policy per expression N.
Each policy tags the route `65002:1N1` when its `from policy` expression
is true and `65002:1N0` when it is false, then moves to the next policy;
the last policy accepts.

| N   | Expression            |
| --- | --------------------- |
| 1   | `( ! P1 )`            |
| 2   | `( ! P1 \|\| T )`     |
| 3   | `( T && ! P1 )`       |
| 4   | `( ! ( P1 \|\| F ) )` |
| 5   | `( ! X )`             |

`dut`'s export to `receiver` is the policy from the issue:

```
policy-statement AUTO-P1 {
    term P1 {
        from policy ( ! P1 );
        then reject;
    }
    then next policy;
}
```

## Results

Collected on vJunos-router 25.4R1.12. Communities on `dut`'s BGP routes:

| Prefix       | 1 `(!P1)` | 2 `(!P1 \|\| T)` | 3 `(T && !P1)` | 4 `(!(P1 \|\| F))` | 5 `(!X)` | X's 65002:351 |
| ------------ | --------- | ---------------- | -------------- | ------------------ | -------- | ------------- |
| 10.40.1.0/24 | F         | T                | F              | F                  | F        | yes           |
| 10.40.2.0/24 | T         | T                | T              | T                  | T        | yes           |
| 10.40.3.0/24 | F         | T                | F              | F                  | F        | yes           |

`receiver` gets 10.40.1.0/24 and 10.40.3.0/24 with the same communities;
`AUTO-P1` rejects 10.40.2.0/24.

- `( ! P )` is true when P rejects and false when P accepts.
- When P has no terminal action, its result is the protocol default
  policy's (accept for BGP routes), so `( ! P )` is false.
- `!` binds tighter than `||`: `( ! P1 || T )` is true for
  10.40.1.0/24, where `! ( P1 || T )` would be false.
- `!` applies to a parenthesized expression: `( ! ( P1 || F ) )`.
- A negated subroutine keeps its route changes: X's community is on
  every route, whatever `( ! X )` evaluates to.
