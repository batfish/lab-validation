# sros_interface_no_port: a router interface bound to nothing

This lab records what SR OS does with a `router "Base"` interface that has an
IPv4 address but neither a `port` nor `loopback` (batfish/batfish#10920).

## Topology

One Nokia SR-SIM router (SR OS 26.3.R1), with no links:

| Node | Interface | Binding    | Address     |
| ---- | --------- | ---------- | ----------- |
| r1   | `system`  | (system)   | 1.1.1.1/32  |
| r1   | `lo`      | `loopback` | 10.0.4.1/32 |
| r1   | `no-port` | (none)     | 10.0.3.0/31 |

`lo` is the control: the same kind of interface with `loopback` configured.
No routing protocol runs, so the lab has no sessions.

## What the device does

- `show router interface` lists `no-port` as `Up` (admin) and `Down/Down`
  (oper, v4/v6), with `n/a` as its Port/SapId. `lo` is `Up` and `Up/Down`, on
  `loopback`.
- In `info json /state router "Base" interface`, `no-port` has `oper-state`
  `dormant`.
- r1's route table has local routes for 1.1.1.1/32 and 10.0.4.1/32, and none
  for 10.0.3.0/31.
- When `loopback` is added to `no-port`, the interface comes up and r1 installs
  a local route for 10.0.3.0/31. When it is removed, both go away again.
  Disabling and then enabling the interface's `admin-state` leaves it down.

The collected files are from the startup configuration. `checks.yaml` checks
that state before collection and changes nothing.
