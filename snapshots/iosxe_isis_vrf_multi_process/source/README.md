# iosxe_isis_vrf_multi_process

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) that each run two IS-IS processes: `core` in the global
routing table and `v1a` bound to VRF `v1` with the `vrf v1` command
under `router isis v1a`. This is the VRF-aware IS-IS
configuration asked about in batfish/batfish#8759.

```text
            10.0.12.0/24  GigabitEthernet2   (global, IS-IS "core", level-2-only)
  r1 ------------------------------------------ r2
  r1 ------------------------------------------ r2
            10.1.12.0/24  GigabitEthernet3   (vrf v1, IS-IS "v1a", level-1)

  Loopback0 (global) 10.255.0.N/32     Loopback1 (vrf v1) 10.254.0.N/32
```

Process `v1a` follows the issue's example: `vrf v1`, a NET in area
49.000b, `is-type level-1`, `log-adjacency-changes` and an
`address-family ipv6` block. GigabitEthernet3 and Loopback1 also carry
IPv6 addresses with `ipv6 router isis v1a`.

## What the devices do

Both adjacencies come up, one per process (`show clns neighbors` lists
them under `Tag core:` and `Tag v1a:`). Each router learns the other's
Loopback0 in the global table as an IS-IS level-2 route (`i L2`) from
`core`, and the other's Loopback1 in VRF `v1` as an IS-IS level-1 route
(`i L1 10.254.0.N/32 [115/20]`) from `v1a`. The VRF's IPv6 loopbacks are
exchanged too, but lab-validation does not collect IPv6 routes.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_isis_vrf_multi_process --collected-dir collected --snapshots-dir snapshots
```

## Results

`test_main_rib_routes` is an expected failure on both nodes
(batfish/batfish#8759): Batfish has neither IS-IS route, the global
`i L2` one nor the VRF `v1` `i L1` one. For IOS, Batfish keeps a single
IS-IS process per VRF, ignores the process tag and does not parse
`vrf <name>` under `router isis`. The `router isis v1a` stanza replaces
the global process `core`, and the `vrf v1` line ends the stanza, so
its `net`, `is-type` and `log-adjacency-changes` are left unparsed. The
process Batfish keeps has no NET and is dropped ("Cannot create IS-IS
process without specifying net-address"). Without the `v1a` stanza,
Batfish computes the global IS-IS routes the device has.

The other tests pass. The routing-policy and filter tests are skipped:
the lab has no cases for them.
