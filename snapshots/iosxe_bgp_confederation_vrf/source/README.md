# iosxe_bgp_confederation_vrf

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). r1 is a member of a BGP confederation (`router bgp 65444`,
`bgp confederation identifier 9589`) and has one eBGP neighbor, r2, in
the `address-family ipv4 vrf TRUSTED` of its BGP process. r2 is in AS
64520, outside the confederation, and peers with r1 as AS 9589. The lab
records which AS r1 presents to a VRF neighbor: the confederation ID,
which the global `bgp confederation identifier` sets, or its sub-AS.

Reference: batfish/batfish#5627, where a confederation member's eBGP
session in a VRF is reported as `NOT_COMPATIBLE` with the member
presenting its sub-AS.

The default-VRF form of the same session is in
`iosxe_bgp_remove_private_as_all_replace_as` (r2 there) and
`iosxe_bgp_confederation` (D2 and D4 there).

## Topology

```text
              10.0.12.0/24
  r1 Gi2 (vrf TRUSTED) ---------------- Gi2 r2
  sub-AS 65444, confed 9589              AS 64520
  Loopback1 192.0.2.1/32 (TRUSTED)       Loopback0 198.51.100.2/32
```

Each router originates its loopback with a `network` statement. If r1
presents 9589, the session is up, r2 has 192.0.2.1/32 with AS path
`9589`, and r1 has 198.51.100.2/32 in VRF TRUSTED with AS path `64520`.
If r1 presented 65444, r2 would refuse r1's OPEN and neither router
would have the other's loopback.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF shows up in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

The one BGP session is expected up. `checks.yaml` checks it from both
sides and each loopback at the other router.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_bgp_confederation_vrf --collected-dir collected --snapshots-dir snapshots
```

## Findings (IOS-XE 17.03.08a)

r1 presents the confederation ID 9589 to its VRF neighbor, as it does in
the default VRF. The session is up, and:

| router | table       | prefix          | AS path |
| ------ | ----------- | --------------- | ------- |
| r2     | default     | 192.0.2.1/32    | `9589`  |
| r1     | VRF TRUSTED | 198.51.100.2/32 | `64520` |

The result was the same after clearing the session from each side,
flapping r2's link and shutting the neighbor on both routers and bringing
it back in either order. With r2's neighbor set to `remote-as 65444`
instead, r2 refuses r1's OPEN with `2/2 (peer in wrong AS) 2 bytes 2575`
(0x2575 = 9589), so r1 sends only the confederation ID to this neighbor.

## Batfish

Batfish applies `bgp confederation identifier` only to the default VRF's
BGP process. It gives r1 local AS 65444 toward r2 and finds the session
`NOT_COMPATIBLE`, so neither router has the other's loopback.
`test_main_rib_routes` and `test_bgp_rib_routes` on r1 and r2 are expected
failures for batfish/batfish#5627.
