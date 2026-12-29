# junos_ext_large_community_regex

Records which standard, extended and large communities a Junos community
regular expression (`policy-options community NAME members "<regex>"`)
matches, for batfish/batfish#1792. It extends `junos_community_regex`,
which has standard communities only, to regexes written for extended
(`target:`) and large (`large:`) communities, to untyped regexes applied
to routes that carry all three kinds, and to how `*` is read in each.

## Topology

```
sender (AS 65001) --- dut (AS 65002)
       ge-0/0/0  <->  ge-0/0/0
       10.0.12.0      10.0.12.1
```

`sender` advertises 20 static routes, `10.1.1.0/24` to `10.1.20.0/24`.
Each carries the same seventeen communities:

```
standard: 65000:100 65000:1001 65001:0 0:100 1:1 1:1000
extended: target:65000:100 target:65000:1001 target:65000:10
          target:65001:100 origin:65000:100 target:1.2.3.4:100
          target:655360L:100
large:    large:65000:1:2 large:65000:10:20 large:65001:1:2
          large:650:100:100
```

`dut`'s import policy `DELETE-BY-REGEX` has one term per route: term
`RE-k` matches `10.1.k.0/24` exactly and does `community delete RE-k`,
where community `RE-k` has a single regex member. So the communities
left on `10.1.k.0/24` on `dut` (`show route protocol bgp detail`) are
those regex `RE-k` does not match, and the ones missing are those it
matches.

## Results (vJunos-router 25.4R1.12)

| Route | Regex               | Communities Junos matched (deleted)                                                        |
| ----- | ------------------- | ------------------------------------------------------------------------------------------ |
| 1     | `target:*:100`      | target:65000:100 target:65000:1001 target:65001:100 target:1.2.3.4:100 target:655360L:100  |
| 2     | `target:*:10`       | all six `target:` communities                                                              |
| 3     | `target:.*:100`     | same as route 1                                                                            |
| 4     | `target:65000:*`    | target:65000:100 target:65000:1001 target:65000:10                                         |
| 5     | `target:*:*`        | all six `target:` communities (not origin:65000:100)                                       |
| 6     | `target:65000:*0`   | none                                                                                       |
| 7     | `target:65000:10.`  | target:65000:100 target:65000:1001                                                         |
| 8     | `65000:10.`         | 65000:100 65000:1001 target:65000:100 target:65000:1001 origin:65000:100 large:65000:10:20 |
| 9     | `*:100`             | 65000:100 0:100                                                                            |
| 10    | `*:*`               | all seventeen                                                                              |
| 11    | `.*:.*`             | all seventeen                                                                              |
| 12    | `large:*:*:*`       | all four `large:` communities                                                              |
| 13    | `large:65000:*:*`   | large:65000:1:2 large:65000:10:20                                                          |
| 14    | `large:*:1:2`       | large:65000:1:2 large:65001:1:2                                                            |
| 15    | `large:65000:*:2`   | large:65000:1:2 (**not** large:65000:10:20)                                                |
| 16    | `large:.*:1:2`      | large:65000:1:2 large:65001:1:2                                                            |
| 17    | `large:65000:1.:2.` | large:65000:10:20                                                                          |
| 18    | `large:65000:*0:2`  | none                                                                                       |
| 19    | `65001:`            | 65001:0                                                                                    |
| 20    | `:100`              | 0:100                                                                                      |

What this shows about Junos:

- An extended-community regex is matched against the community as Junos
  prints it, `target:GA:LA`, and is searched for anywhere: `*` before
  the value is `.*`, not "any administrator, value whole". `target:*:100`
  matches `target:65000:1001` (route 1), exactly as `target:.*:100`
  does (route 3), and `target:65000:10.` matches `target:65000:1001`
  (route 7). This differs from a standard-community regex, where `*:100`
  matches only a value of exactly 100 (route 9; see also
  `junos_community_regex`).
- In a large-community regex, `*` stands for one field and the field
  after it must match whole: `large:65000:*:2` matches
  `large:65000:1:2` but not `large:65000:10:20` (route 15), which
  `large:65000:.*:2` searched anywhere would match. No candidate here
  separates `large:*:1:2` from `large:.*:1:2` (routes 14 and 16).
- `*0` after a colon (`target:65000:*0`, `large:65000:*0:2`) matches
  none of the candidates: it is not "anything ending in 0", which is
  consistent with `*` repeating the colon.
- A regex without a type prefix applies to all three kinds. `65000:10.`
  (route 8) matches standard, `target:`, `origin:`, and `large:`
  communities that contain the text.
  `*:*` and `.*:.*` match every community.
  `*:100` (route 9), however, matches only the standard communities
  whose value is exactly 100: neither `target:65000:100` nor
  `large:650:100:100`.
- A regex with nothing on one side of the colon matches only the
  standard community with 0 there: `65001:` matches `65001:0`, not
  `target:65001:100` or `large:65001:1:2`; `:100` matches `0:100`, not
  `65000:100`.
- Junos rejects `*:100|1:1` at commit:

  ```
  [edit policy-options community T19]
    'members "*:100|1:1"'
      Unknown extended community type
  error: configuration check-out failed
  ```

  so that case is not in the configs.

## Batfish modeling notes (batfish/batfish#1792)

Batfish converts a Junos community regex to a Java regex (`:*` to
`:.*`, a leading `*` to `.*`) and searches for it in a rendering of each
community in which an extended community is the empty string and a large
community is `GA:LD1:LD2`, without the `large:` prefix. So:

- No `target:` or `large:` regex matches anything (routes 1-5, 7 and
  12-17 keep the communities the device deletes).
- Untyped regexes never match an extended community (routes 8, 10, 11).
- `*:100` deletes 65000:1001 and large:650:100:100 as well (route 9).

It agrees with the device on routes 6 and 18 (nothing deleted) and 19
and 20 (Batfish reads `65001:` and `:100` as the literal communities
65001:0 and 0:100, with a parse warning). `test_bgp_rib_routes` on `dut`
fails and is skipped in `validation/sickbay.yaml` for
batfish/batfish#1792.

## Sessions

The single eBGP session `sender`--`dut` must be up; `checks.yaml`
checks it and every test route on `dut`. No session is down by design.
