# junos_route_target_regex_admin

Records whether a Junos route-target regex (`policy-options community
NAME members "target:<n>:*"`) matches route targets whose global
administrator has the same numeric value but is printed differently: as
a 4-byte AS with the `L` suffix (`target:65000L:100`) or as an IPv4
address (`target:0.0.253.232:100`; 0.0.253.232 is 65000 as a 32-bit
number). It also records whether a regex may name an administrator above
65535, with or without the suffix. For batfish/batfish#10939.

It extends `junos_ext_large_community_regex`, which shows that Junos
prints `target:655360L:100` with the suffix and that `target:65000:*`
matches 2-byte route targets of administrator 65000, but has no route
target of another form with the same administrator value.

## Topology

```
sender (AS 65001) --- dut (AS 65002)
       ge-0/0/0  <->  ge-0/0/0
       10.0.12.0      10.0.12.1
```

`sender` advertises four static routes, `10.1.1.0/24` to `10.1.4.0/24`.
Each carries the same four route targets:

```
target:65000:100 target:65000L:100 target:0.0.253.232:100 target:655360L:100
```

`dut`'s import policy `DELETE-BY-REGEX` has one term per case: term
`RE-k` matches `10.1.k.0/24` exactly and does `community delete RE-k`,
where community `RE-k` has a single regex member. So the route targets
left on `10.1.k.0/24` on `dut` (`show route protocol bgp detail`) are
those that regex `RE-k` does not match. `10.1.4.0/24` has nothing deleted
and records how each route target is received and printed.

## Results (vJunos-router 25.4R1.12)

| Route | Regex              | Route targets Junos matched (deleted) |
| ----- | ------------------ | ------------------------------------- |
| 1     | `target:65000:*`   | target:65000:100                      |
| 2     | `target:655360L:*` | target:655360L:100                    |
| 3     | `target:65000L:*`  | target:65000L:100                     |
| 4     | (none)             | none                                  |

What this shows about Junos:

- The global administrator is matched as Junos prints it, not by value.
  `target:65000:*` does not match `target:65000L:100` or
  `target:0.0.253.232:100`, though each has administrator 65000 (route
  1), and `target:65000L:*` matches only `target:65000L:100`, not the
  2-byte `target:65000:100` (route 3).
- A regex may name a 4-byte administrator with the `L` suffix, and it
  then matches the route target printed with the suffix (route 2).
- A regex that names an administrator above 65535 without the suffix is
  rejected at commit, so it is not in the configs:

  ```
  [edit policy-options community RE-2]
    'members target:655360:*'
      invalid autonomous system value at '655360' not in range 1 to 65535. Use '655360L' Long format to specify 4 byte AS
  error: configuration check-out failed
  ```

  When that member was in the startup config instead, the config was
  loaded without that check and rpd on `dut` dumped core over and over
  until it was no longer restarted. So the member must not be put back
  in this lab's startup config.

## Batfish modeling notes

Batfish renders an extended community as the empty string when it
matches a Junos community regex against it (batfish/lab-validation#575),
so `target:655360L:*` and `target:65000L:*` delete nothing in Batfish.
It converts `target:65000:*` to a match on the administrator's value
instead, which deletes the 2-byte, 4-byte, and IPv4 route targets of
administrator 65000. `test_bgp_rib_routes` on `dut` is an expected
failure in `validation/sickbay.yaml` for both. The results above say how
the administrator must be matched: as Junos prints it, with the `L`
suffix for a 4-byte AS and dotted for an IPv4 address.

## Sessions

The single eBGP session `sender`--`dut` must be up. `checks.yaml` checks
it and each test route on `dut`. No session is down by design.
