# sros_interface_admin_down: a router interface with `admin-state disable`

This lab records what SR OS does with a `router "Base"` interface whose
`admin-state` is `disable` (batfish/batfish#10898).

## Topology

Two Nokia SR-SIM routers (SR OS 26.3.R1), joined by two links:

```
r1 1/1/c1/1 ---- 1/1/c1/1 r2
r1 1/1/c2/1 ---- 1/1/c2/1 r2
```

| Node | Interface    | Port     | Address     | admin-state |
| ---- | ------------ | -------- | ----------- | ----------- |
| r1   | `up`         | 1/1/c1/1 | 10.0.1.0/31 | (default)   |
| r1   | `down`       | 1/1/c2/1 | 10.0.2.0/31 | `disable`   |
| r2   | `to-r1-up`   | 1/1/c1/1 | 10.0.1.1/31 | (default)   |
| r2   | `to-r1-down` | 1/1/c2/1 | 10.0.2.1/31 | (default)   |

All four ports are enabled and linked, so the port under r1's `down` is up and
only the interface's own `admin-state` can keep it down. `up` is the control: the
same configuration without `admin-state disable`. No routing protocol runs.

## What the device does

- `show router interface` on r1 lists `down` as `Down` (admin) and `Down/Down`
  (oper, v4/v6), on port 1/1/c2/1, while `show port 1/1/c2/1` has the port
  `Oper State : up`. `up` is `Up` and `Up/Down`.
- r1's route table has local routes for 1.1.1.1/32 and 10.0.1.0/31, and none
  for 10.0.2.0/31. r2 has its own local route for 10.0.2.0/31.
- With `admin-state enable` on `down`, the interface comes up and r1 installs a
  local route for 10.0.2.0/31; with `disable` again both go away.

The collected files are with `disable`, and `checks.yaml` checks that state
before collection; it does not toggle `admin-state`.

## What Batfish does

Batfish does not read the `admin-state` of a router interface: it has r1's
`down` active and installs a connected route for 10.0.2.0/31. The two tests
that show it, `test_interface_properties` and `test_main_rib_routes` on r1, are
expected failures in `../validation/sickbay.yaml`, citing batfish/batfish#10898.
