# iosxr_bgp_med_empty_as_path

Tests whether IOS XR compares MED between two paths whose AS paths are
empty. It does, on IOS XRv 6.0.1 and IOS XRv 9000 6.0.1.

## Topology

Two IOS XR routers under test and two FRR 10.7.1 peers, all in AS 65000
and connected by iBGP.

| Node  | Router ID   | Links                                 |
| ----- | ----------- | ------------------------------------- |
| xrv   | 10.255.0.11 | Gi0/0/0/0 10.1.1.0/31 to frr-a eth1   |
|       |             | Gi0/0/0/1 10.1.2.0/31 to frr-b eth1   |
| xrv9k | 10.255.0.12 | Gi0/0/0/0 10.2.1.0/31 to frr-a eth2   |
|       |             | Gi0/0/0/1 10.2.2.0/31 to frr-b eth2   |
| frr-a | 10.255.0.9  | originates both prefixes with MED 50  |
| frr-b | 10.255.0.2  | originates both prefixes with MED 100 |

| Prefix          | AS path on both paths |
| --------------- | --------------------- |
| 192.0.2.0/24    | empty                 |
| 198.51.100.0/24 | 64999 (prepended)     |

If MED is compared, the path from frr-a (MED 50) wins. If not, the
router-ID tiebreak picks frr-b.

`xrv` is the `cisco_xrv` kind and sets `QEMU_CPU: qemu64`; see
`infra/README.md`.

## Results

Both XR routers select the path from frr-a for both prefixes.
`show bgp 192.0.2.0/24 bestpath-compare` reports "best of local AS" for
it and "Higher MED than best path (path #1)" for the path from frr-b.

Batfish (75d221fcb5) selects the path from frr-b for 192.0.2.0/24: its
IOS-XR default does not compare MED between paths with empty AS paths
(batfish/batfish#10559). 198.51.100.0/24 is a control that both compare.

`test_bgp_rib_routes` and `test_main_rib_routes` on both XR routers are
sickbayed for batfish/batfish#10559, and `test_interface_properties` on
the FRR nodes for batfish/lab-validation#43. `checks.yaml` verifies the
four iBGP sessions from the FRR side, since `validate` has no IOS XR
checks.
