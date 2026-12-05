# Junos Policy-Expression Lab

How does Junos evaluate policy expressions used as subroutines,
`from policy (X || Y)` and `from policy (X && Y)`, and the list form
`from policy [ X Y ]`, when a policy accepts, rejects, or has no
terminal action? Companion to `junos_policy_subroutine_default`, which
covers a single subroutine.

## Topology

Same as `junos_policy_subroutine_default`:

```
sender (AS 65001) --- dut (AS 65002) --- receiver (AS 65003)
```

`sender` originates 10.40.1-3.0/24 (statics) to `dut`. `dut` has
statics 10.60.1-3.0/24 and exports both sets to `receiver`.

## Method

On `dut`, policy `A` accepts `x.x.1.0/24`, rejects `x.x.2.0/24`, and has
no term for `x.x.3.0/24`. `T` accepts and `F` rejects everything.

`dut`'s import from `sender` and export to `receiver` are chains with
one policy per expression N. Each policy tags the route with a marker
and ends with `next policy`: import `65002:1N1` (true) or `65002:1N0`
(false), export `65002:2N1` or `65002:2N0`.

| N   | Expression   |
| --- | ------------ |
| 1   | `A`          |
| 2   | `(A \|\| F)` |
| 3   | `(A \|\| T)` |
| 4   | `(F \|\| A)` |
| 5   | `(A && T)`   |
| 6   | `(A && F)`   |
| 7   | `(T && A)`   |
| 8   | `[ A F ]`    |
| 9   | `[ A T ]`    |

Expressions 10-15 test whether a subroutine's route changes survive. Each
has its own copies of its operands, and each copy adds a community when
it runs: import `65002:3NNk`, export `65002:4NNk`, where k is 1 for the
left operand X and 2 for the right operand Y. X behaves like `A`
(accept, reject, or no action, by prefix) after adding its community;
Yt then accepts and Yf then rejects.

| N   | Expression    |
| --- | ------------- |
| 10  | `X`           |
| 11  | `(X \|\| Yt)` |
| 12  | `(X \|\| Yf)` |
| 13  | `(X && Yt)`   |
| 14  | `(X && Yf)`   |
| 15  | `[ X Yt ]`    |

## Results

Deployed 2026-12-05 on vJunos-router 25.4R1.12. All 10 checks passed.
Expression values from the markers on `receiver` (static routes are
only exported). For expressions 10-15, `x` and `y` list the operands
whose communities are on the route.

Import:

| Prefix       | `A` | `(A \|\| F)` | `(A \|\| T)` | `(F \|\| A)` | `(A && T)` | `(A && F)` | `(T && A)` | `[A F]` | `[A T]` |
| ------------ | --- | ------------ | ------------ | ------------ | ---------- | ---------- | ---------- | ------- | ------- |
| 10.40.1.0/24 | T   | T            | T            | T            | T          | F          | T          | T       | T       |
| 10.40.2.0/24 | F   | F            | T            | F            | F          | F          | F          | F       | F       |
| 10.40.3.0/24 | T   | T            | T            | T            | T          | F          | T          | F       | T       |

| Prefix       | 10 `X` | 11 `(X \|\| Yt)` | 12 `(X \|\| Yf)` | 13 `(X && Yt)` | 14 `(X && Yf)` | 15 `[X Yt]` |
| ------------ | ------ | ---------------- | ---------------- | -------------- | -------------- | ----------- |
| 10.40.1.0/24 | Tx     | Tx               | Tx               | Txy            | Fxy            | Tx          |
| 10.40.2.0/24 | Fx     | Txy              | Fxy              | Fx             | Fx             | Fx          |
| 10.40.3.0/24 | Tx     | Tx               | Tx               | Txy            | Fxy            | Txy         |

Export:

| Prefix       | `A` | `(A \|\| F)` | `(A \|\| T)` | `(F \|\| A)` | `(A && T)` | `(A && F)` | `(T && A)` | `[A F]` | `[A T]` |
| ------------ | --- | ------------ | ------------ | ------------ | ---------- | ---------- | ---------- | ------- | ------- |
| 10.40.1.0/24 | T   | T            | T            | T            | T          | F          | T          | T       | T       |
| 10.40.2.0/24 | F   | F            | T            | F            | F          | F          | F          | F       | F       |
| 10.40.3.0/24 | T   | T            | T            | T            | T          | F          | T          | F       | T       |
| 10.60.1.0/24 | T   | T            | T            | T            | T          | F          | T          | T       | T       |
| 10.60.2.0/24 | F   | F            | T            | F            | F          | F          | F          | F       | F       |
| 10.60.3.0/24 | F   | F            | F            | F            | T          | F          | F          | F       | T       |

| Prefix       | 10 `X` | 11 `(X \|\| Yt)` | 12 `(X \|\| Yf)` | 13 `(X && Yt)` | 14 `(X && Yf)` | 15 `[X Yt]` |
| ------------ | ------ | ---------------- | ---------------- | -------------- | -------------- | ----------- |
| 10.40.1.0/24 | Tx     | Tx               | Tx               | Txy            | Fxy            | Tx          |
| 10.40.2.0/24 | Fx     | Txy              | Fxy              | Fx             | Fx             | Fx          |
| 10.40.3.0/24 | Tx     | Tx               | Tx               | Txy            | Fxy            | Txy         |
| 10.60.1.0/24 | Tx     | Tx               | Tx               | Txy            | Fxy            | Tx          |
| 10.60.2.0/24 | Fx     | Txy              | Fxy              | Fx             | Fx             | Fx          |
| 10.60.3.0/24 | Fx     | Fx               | Fx               | Txy            | Fxy            | Txy         |

Calling a policy's result accept, reject, or none (no terminal action):

- `(X || Y)` is X's result unless X rejects; then it is Y's result. A
  left operand with no action short-circuits: `(A || T)` is false for
  exported static 10.60.3.0/24.
- `(X && Y)` is X's result if X rejects; otherwise it is Y's result.
  `(A && T)` is true for 10.60.3.0/24.
- `[ X Y ]` is the first result that is accept or reject, like a policy
  chain.
- A result of none takes the protocol default policy's result: true for
  BGP routes, false for static routes on export.
- Every operand that is evaluated keeps its route changes, whatever its
  result and the expression's: `(X && Yf)` is false for 10.40.1.0/24
  and carries both X's and Y's communities. An operand that is not
  evaluated changes nothing.

## Batfish triage

The BGP RIB tests on `dut` and `receiver` are sickbayed for
batfish/batfish#10564. Batfish wraps each parenthesized expression in a
synthetic policy that accepts when the expression is true and otherwise
falls through to the default policy, so every such expression is true
for BGP routes. It also evaluates `[ X Y ]` as AND.
batfish/batfish#10565 matches the device on every marker, including
the operand communities of expressions 10-15.
