# junos_isis_default_timers

Shows the IS-IS hello interval and hold time Junos 25.4R1.12
(vJunos-router) uses when neither `hello-interval` nor `hold-time` is
configured, on a point-to-point interface and on both ends of a LAN
interface: the designated IS (DIS) and the router that is not.

## Topology

Two vJunos-router nodes, r1 and r2, joined by two links. IS-IS runs at
level 2 only (`level 1 disable`); lo0.0 is passive.

| Node | lo0           | ge-0/0/0 (eth1), point-to-point | ge-0/0/1 (eth2), LAN |
| ---- | ------------- | ------------------------------- | -------------------- |
| r1   | 10.255.0.1/32 | 10.0.12.0/31                    | 10.0.21.1/24         |
| r2   | 10.255.0.2/32 | 10.0.12.1/31                    | 10.0.21.2/24         |

ge-0/0/0.0 is configured `point-to-point`; ge-0/0/1.0 is a broadcast
interface. r1 has level 2 priority 100 on ge-0/0/1.0 and r2 the default
64, so r1 is always the DIS. That way the DIS does not depend on the
tie-break on MAC address.

The IS-IS metrics are set so that each router reaches the other's
loopback over a different link: out of r1, ge-0/0/0 is 10 and
ge-0/0/1 is 20; out of r2, ge-0/0/0 is 20 and ge-0/0/1 is 10. Junos
uses a link in SPF only when both ends report the adjacency, so
`checks.yaml` can show that both adjacencies are up from routes alone:
r1 reaches 10.255.0.2/32 via 10.0.12.1 and r2 reaches 10.255.0.1/32
via 10.0.21.1.

## Results

`show isis interface detail` on the two routers:

| Interface     | Role           | Hello (s) | Hold (s) |
| ------------- | -------------- | --------- | -------- |
| r1 ge-0/0/0.0 | point-to-point | 9         | 27       |
| r2 ge-0/0/0.0 | point-to-point | 9         | 27       |
| r1 ge-0/0/1.0 | LAN, DIS       | 3         | 9        |
| r2 ge-0/0/1.0 | LAN, not DIS   | 9         | 27       |

So the defaults are a 9-second hello and a hold time of three hellos.
The DIS uses a third of both. A LAN interface with no adjacency (and so
no DIS) shows 9 and 27, even on r1 with its higher priority. When r1
gets its LAN adjacency back, it is the DIS again, at 3 and 9.

`test_isis_interface_timers` compares these values with the hello
interval and hold time in Batfish's vendor-independent model of each
interface level (the `viModel` question). Batfish keeps the values
only when they are configured, so it has neither one on any of these
interfaces. That is the expected failure in `validation/sickbay.yaml`
(batfish/batfish#1606).

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name junos_isis_default_timers --collected-dir collected --snapshots-dir snapshots
```

vJunos-router creates its ge- interfaces a few minutes after it first
answers SSH. Until then `health-check` finds no IS-IS adjacency and
passes, so wait for `validate` to pass before collecting.
