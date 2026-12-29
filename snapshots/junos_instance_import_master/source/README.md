# junos_instance_import_master

Shows what Junos does with an `instance-import` policy whose term names
the default routing instance as `from instance master`
(batfish/batfish#6398).

## Topology

Single vJunos-router node `r1`, no links. Every route is a static
`discard` route or a loopback, so the result needs no peer and no
routing protocol.

## Configuration (`source/configs/r1.cfg`)

- Master instance (`inet.0`): static discard routes `10.100.1.0/24` and
  `10.100.2.0/24`, loopback `lo0.0` 10.255.0.1/32.
- `RED` virtual-router: loopback `lo0.1` 10.255.1.1/32 and
  `routing-options instance-import IMPORT-FROM-MASTER`.
- `IMPORT-FROM-MASTER`: term `MASTER` matches
  `from { instance master; route-filter 10.100.1.0/24 exact; }` and
  accepts; term `REJECT` rejects everything else.

`10.100.2.0/24` is a control: it is in `inet.0` but no term accepts it.

## Observed behavior (vJunos-router 25.4R1.12)

`RED.inet.0` holds `10.100.1.0/24` as a Static/5 discard route in state
`Secondary`, with primary routing table `inet.0`. `10.100.2.0/24` stays
in `inet.0` only. So `from instance master` matches routes of the default
instance, and the policy imports them.

Junos does not accept `default` here: a term with `from instance default`
fails commit with `no instance default`. `master` is the only name for
the default instance in this statement.

## Checks

`checks.yaml` confirms both master static routes and the RED loopback.
The leaked route in `RED.inet.0` is not checked: whether it is there is
the result. The lab has no routing sessions.

## Batfish

Batfish does not install `10.100.1.0/24` in VRF `RED`, so
`test_main_rib_routes` for `r1` is an expected failure citing
batfish/batfish#6398.
