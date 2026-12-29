# junos_community_regex

Records which standard communities a Junos community regular expression
(`policy-options community NAME members "<regex>"`) matches, for
batfish/batfish#1792. Batfish converts a Junos community regex to a Java
regex by rewriting `:*` to `:.*` and a leading `*` to `.*`, and then
searches the community's `ASN:value` string for it anywhere. This lab
shows where Junos agrees with that and where it does not.

## Topology

```
sender (AS 65001) --- dut (AS 65002)
       ge-0/0/0  <->  ge-0/0/0
       10.0.12.0      10.0.12.1
```

`sender` advertises 25 static routes, `10.1.1.0/24` to `10.1.25.0/24`.
Each carries the same eleven standard communities:

```
65001:100 65001:1001 65001:10 65001:1010 65011:100 5001:100
1:100 65001:1 100:65001 650:1 1:1
```

`dut`'s import policy `DELETE-BY-REGEX` has one term per route: term
`RE-k` matches `10.1.k.0/24` exactly and does `community delete RE-k`,
where community `RE-k` has a single regex member. So the communities
left on `10.1.k.0/24` on `dut` are the candidates that regex `RE-k`
does not match, and the ones missing are those it does. `community
delete` uses the same per-community match as `from community`.

## Results (vJunos-router 25.4R1.12)

| Route | Regex             | Communities Junos matched (deleted)                      |
| ----- | ----------------- | -------------------------------------------------------- |
| 1     | `^65001:100$`     | 65001:100                                                |
| 2     | `65001:10.`       | 65001:100 65001:1001 65001:1010                          |
| 3     | `5001:10.`        | 65001:100 65001:1001 65001:1010 5001:100                 |
| 4     | `1:1.*`           | every candidate except 100:65001 and 650:1               |
| 5     | `^[0-9]+:1$`      | 65001:1 650:1 1:1                                        |
| 6     | `^65001:1001?$`   | 65001:100 65001:1001                                     |
| 7     | `65001:*`         | 65001:100 65001:1001 65001:10 65001:1010 65001:1         |
| 8     | `*:100`           | 65001:100 65011:100 5001:100 1:100 (**not** 65001:1001)  |
| 9     | `.*:100`          | 65001:100 65001:1001 65011:100 5001:100 1:100            |
| 10    | `*:10`            | 65001:10 only                                            |
| 11    | `65001:*0`        | none                                                     |
| 12    | `*:*`             | all                                                      |
| 13    | `^65001:10{2}$`   | 65001:100                                                |
| 14    | `^65001:(10){2}$` | 65001:1010                                               |
| 15    | `65001:10{2}`     | 65001:100 65001:1001                                     |
| 16    | `^65001:10{2,}$`  | 65001:100                                                |
| 17    | `65001:1[0-9]{3}` | 65001:1001 65001:1010                                    |
| 18    | `65001:10+`       | 65001:100 65001:1001 65001:10 65001:1010                 |
| 19    | `65001_100`       | none                                                     |
| 20    | `_100`            | none                                                     |
| 21    | `.*`              | all                                                      |
| 22    | `65001:`          | none                                                     |
| 23    | `:100`            | none                                                     |
| 24    | `65001:100\|1:1`  | every candidate except 100:65001 and 650:1               |
| 25    | `[0-9]:100`       | 65001:100 65001:1001 65001:1010 65011:100 5001:100 1:100 |

What this shows about Junos:

- A regex with no leading `*` is searched for anywhere in `ASN:value`,
  as with `^`/`$` absent in a POSIX regex (routes 2, 3, 4, 15, 25):
  `5001:10.` matches `65001:1001`.
- `*` standing alone before the colon is not `.*`. `*:100` matches
  only communities whose value is exactly 100, and `*:10` only
  `65001:10`: `*` matches any ASN and the value after the colon is
  matched whole. Written out as `.*:100` (route 9), the regex is
  searched for anywhere again and also matches `65001:1001`.
- `*` standing alone after the colon (`65001:*`, `*:*`) matches any
  value. `65001:*0` is not "65001: then anything ending in 0": it
  matches no candidate. That is consistent with `*` repeating the colon,
  as in a POSIX regex, but no route here carries a community that would
  confirm it.
- A regex with nothing on one side of the colon (`65001:`, `:100`)
  commits but matches none of the candidates.
- `_` is not a delimiter in Junos community regexes: `65001_100` and
  `_100` (routes 19, 20) match none of the candidates. The page that
  batfish/batfish#1792 links for `_` documents JunosE, a different OS.
- A regex with no colon (`.*`, route 21) matches every community.
- `{n}`, `{n,}`, `+`, `?`, `|`, `[...]` and `(...)` behave as in POSIX
  extended regexes.
- Junos rejects a bare `*` at commit
  (`bad regex -- repetition-operator operand invalid`).

## Batfish modeling notes (batfish/batfish#1792)

Batfish's conversion (`:*` to `:.*`, leading `*` to `.*`, then a
search anywhere in the string) agrees with the device on 22 of the 25
routes. It differs on the three where `*` is not followed by the end of
the regex:

| Route | Regex      | Batfish's regex | Matched by Batfish, not by Junos                         |
| ----- | ---------- | --------------- | -------------------------------------------------------- |
| 8     | `*:100`    | `.*:100`        | 65001:1001                                               |
| 10    | `*:10`     | `.*:10`         | 65001:100 65001:1001 65001:1010 65011:100 5001:100 1:100 |
| 11    | `65001:*0` | `65001:.*0`     | 65001:100 65001:1001 65001:10 65001:1010                 |

Batfish therefore deletes more communities than the device on these
routes, and `test_bgp_rib_routes` fails on `dut`; it is skipped in
`validation/sickbay.yaml` for batfish/batfish#1792.

Batfish reads `65001:` and `:100` as the literal communities
`65001:0` and `0:100` (with a parse warning for the first). Neither is
on the routes, so it matches nothing, as the device does.

## Sessions

The single eBGP session `sender`--`dut` must be up; `checks.yaml`
checks it and every test route on `dut`. No session is down by design.
