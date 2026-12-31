# fortios_policy_negate: negated source, destination and service in a firewall policy

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3)
between two FRR hosts. Three firewall policies from port2 to port3 each
negate one of their match fields with `set srcaddr-negate enable`,
`set dstaddr-negate enable` or `set service-negate enable`. This is the
construct of batfish/batfish#10569.

```text
  h2 eth1 192.0.2.2 --- port2 192.0.2.1  fgt  198.51.100.1 port3 --- eth1 198.51.100.10 h3
```

| policy | name             | srcaddr                                | dstaddr                             | service                   |
| ------ | ---------------- | -------------------------------------- | ----------------------------------- | ------------------------- |
| 1      | `SRC-NEGATE`     | **not** `blocked_net` (192.0.2.128/25) | `server` (198.51.100.10/32)         | `HTTPS-443` (tcp/443)     |
| 2      | `DST-NEGATE`     | `all`                                  | **not** `server` (198.51.100.10/32) | `TCP-8080` (tcp/8080)     |
| 3      | `SERVICE-NEGATE` | `all`                                  | `server3` (198.51.100.30/32)        | **not** `TCP-22` (tcp/22) |

All three accept. No other policy exists, so traffic that no policy matches
meets the implicit deny (policy 0).

## What the device does

A negated field matches what its objects do not match. The FortiGate's own
policy lookup (`diagnose firewall iprope lookup`, the CLI form of the GUI's
policy lookup), which `checks.yaml` runs for each packet below, reports:

| packet (tcp, in on port2)          | device policy        | verdict |
| ---------------------------------- | -------------------- | ------- |
| 192.0.2.10:9 -> 198.51.100.10:443  | 1 (`SRC-NEGATE`)     | permit  |
| 192.0.2.200:9 -> 198.51.100.10:443 | 0 (implicit deny)    | deny    |
| 192.0.2.10:9 -> 198.51.100.10:8080 | 0 (implicit deny)    | deny    |
| 192.0.2.10:9 -> 198.51.100.20:8080 | 2 (`DST-NEGATE`)     | permit  |
| 192.0.2.10:9 -> 198.51.100.30:22   | 0 (implicit deny)    | deny    |
| 192.0.2.10:9 -> 198.51.100.30:23   | 3 (`SERVICE-NEGATE`) | permit  |

Each policy matches only packets the others do not, so each pair of
packets shows one option: the first of a pair is in the negated object and
the second is not.

The answers come from the negation: with `srcaddr-negate` and
`service-negate` unset on the running device, the lookups for policies 1
and 3 gave the opposite policies, and with them set again they gave the
ones above. Flapping port2 and port3 and moving the policies into another
order gave the same answers.

`validation/filter_matches.json` records these verdicts for Batfish's
filter `zone~port2~to~zone~port3`, the one that holds the port2 to port3
policies. The lab test `test_filter_matches` asks Batfish's `testFilters`
for the same packets.

## What Batfish does

Before batfish/batfish#10569 is fixed, Batfish reports each `*-negate`
line as "This syntax is unrecognized" and models the policy with the field
not negated, so it gives each of the six packets the opposite verdict.

## Notes

- The VM's evaluation license does not let it forward traffic between the
  hosts, so the lab takes the device's verdicts from its policy lookup, as
  the ASA labs take them from packet-tracer, and sends no traffic. The
  hosts exist so that port2 and port3 are up.
- 198.51.100.20 and 198.51.100.30 are not hosts; they are in port3's
  connected subnet, which is all the policy lookup needs.
- The packets' source port is 9 so that each lookup command, after the
  `fgt # ` prompt, fits in the terminal's 80 columns. A longer command is
  wrapped, and `lab_builder collect` then fails to collect its output.
- No routing protocol runs.
