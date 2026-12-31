# sros_ies_admin_state: interfaces of a disabled IES service

This lab records the admin and operational state SR OS gives an interface of
an IES service that is not enabled (batfish/batfish#10921).

## Topology

One Nokia SR-SIM router, r1 (SR OS 26.3.R1, SR-1), with no links. It has
three IES services, each with a loopback interface:

| Service       | service-id | Service admin-state | Interface              | Interface admin-state | Address     |
| ------------- | ---------- | ------------------- | ---------------------- | --------------------- | ----------- |
| `svc-on`      | 10         | `enable`            | `ies-svc-on-loop`      | (default)             | 10.1.1.0/31 |
| `svc-on`      | 10         | `enable`            | `ies-svc-on-loop-off`  | `disable`             | 10.1.2.0/31 |
| `svc-off`     | 20         | `disable`           | `ies-svc-off-loop`     | (default)             | 10.2.1.0/31 |
| `svc-default` | 30         | (none)              | `ies-svc-default-loop` | (default)             | 10.3.1.0/31 |

`ies-svc-on-loop` is the control for an interface that is up, and
`ies-svc-on-loop-off` the control for an interface that is admin down of its
own. No routing protocol runs.

## What the device does

- `show service service-using ies` lists `svc-on` as `Up`/`Up` (Adm/Opr) and
  both `svc-off` and `svc-default` as `Down`/`Down`: a service with no
  `admin-state` is disabled.
- `show router interface` lists the interfaces of `svc-off` and `svc-default`
  as admin `Up`, oper `Down/Down`. The service's admin state does not change
  the interface's admin state; it keeps the interface operationally down.
- `ies-svc-on-loop` is `Up` and `Up/Down`; `ies-svc-on-loop-off` is `Down` and
  `Down/Down`.
- r1's route table has a local route for 10.1.1.0/31 only: none for the
  interfaces that are down.
- Enabling `svc-off` and `svc-default` brings their interfaces oper `Up`, and
  disabling `svc-on` takes its enabled interface oper `Down`; the Adm column of
  each interface stays as its own `admin-state` throughout.

The collected files are of the startup configuration; `checks.yaml` checks
that state before collection and does not change the configuration.

## What is compared

`test_interface_properties` compares each interface's Adm column in
`show router interface` with Batfish's Admin_Up, and its oper state with
Batfish's Active.
