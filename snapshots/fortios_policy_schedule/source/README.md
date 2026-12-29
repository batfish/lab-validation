# fortios_policy_schedule: a firewall policy's one-time schedule

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3)
between two FRR hosts. Three firewall policies from port2 to port3 accept
one TCP port each and differ only in the schedule that `set schedule`
names: a one-time schedule that ended in 2025, a one-time schedule that
runs until 2037, and the predefined `always`. This is the construct of
batfish/batfish#10678.

```text
  h2 eth1 10.0.2.2 --- port2 10.0.2.1  fgt  10.0.3.1 port3 --- eth1 10.0.3.2 h3
```

| policy | name             | service  | schedule       | schedule window                                |
| ------ | ---------------- | -------- | -------------- | ---------------------------------------------- |
| 1      | `ENDED-TCP-80`   | tcp/80   | `ended-window` | one-time, 10:00 2025/08/18 to 19:00 2025/08/22 |
| 2      | `OPEN-TCP-8080`  | tcp/8080 | `open-window`  | one-time, 00:00 2020/01/01 to 23:59 2037/12/31 |
| 3      | `ALWAYS-TCP-443` | tcp/443  | `always`       | predefined recurring, every day                |

All three accept from `all` to `all`. No other policy exists, so traffic
that no active policy matches meets the implicit deny (policy 0).

## What the device does

A policy whose schedule is not active is not used: FortiOS skips it, and
with no other matching policy the implicit deny applies. The FortiGate's
own policy lookup (`diagnose firewall iprope lookup`, the CLI form of the
GUI's policy lookup), which `checks.yaml` runs for each packet below,
reports:

| packet (in on port2)                | device policy     | verdict |
| ----------------------------------- | ----------------- | ------- |
| tcp 10.0.2.2:40000 -> 10.0.3.2:80   | 0 (implicit deny) | deny    |
| tcp 10.0.2.2:40000 -> 10.0.3.2:8080 | 2 (`open-window`) | permit  |
| tcp 10.0.2.2:40000 -> 10.0.3.2:443  | 3 (`always`)      | permit  |

Policy 1's match is what the lookup skips. With `ended-window`'s end moved
to 2040 on the running device, the lookup for tcp/80 returned policy 1, and
with it put back to 2025 it returned policy 0 again. Disabling and
re-enabling policy 1, moving it after policy 3, flapping port2 and port3,
and other source addresses and ports gave the same answers.

`validation/filter_matches.json` records these verdicts for Batfish's
filter `zone~port2~to~zone~port3`, the one that holds the port2 to port3
policies. The lab test `test_filter_matches` asks Batfish's `testFilters`
for the same packets.

The collected configuration (`configs/fgt/show.txt`) has the schedules
under `config firewall schedule onetime` and the policies under
`config firewall policy`; `show/fgt/get_system_status.txt` has the
device's clock (`System time`) at collection, after `ended-window` ended
and before `open-window` ends. The lab stays the same until 2037.

## What Batfish does

Before batfish/batfish#10678 is fixed, Batfish reports `set schedule` and
every line of `config firewall schedule onetime` as "This syntax is
unrecognized" and treats every policy as always active, so it permits
tcp/80 by policy 1.

## Notes

- FortiOS 8.0.3 takes a one-time schedule's `start` and `end` unquoted, as
  `set start 10:00 2025/08/18`. The quoted form,
  `set start "10:00 2025/08/18"`, is rejected as an incomplete command
  (return code -160), and the boot then fails at the `next` with
  "Start time must be earlier than end time". The year must be between
  2001 and 2050.
- The VM's evaluation license is reported invalid (more CPUs than it
  allows), and it does not forward traffic between the hosts; the debug
  flow stops after the route lookup, for the `always` policy too. The lab
  therefore takes the device's verdicts from its policy lookup, as the ASA
  labs take them from packet-tracer, and sends no traffic.
- A recurring schedule is not in the lab: whether it is active depends on
  the time of day when the lab is collected.
- No routing protocol runs. The hosts exist so that port2 and port3 are up.
