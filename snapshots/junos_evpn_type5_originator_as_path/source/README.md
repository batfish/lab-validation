# junos_evpn_type5_originator_as_path

The AS path a Junos PE holds, and the one it advertises, for an EVPN type 5
(IP prefix) route that it originates for a route learned over eBGP in a VRF,
for batfish/batfish#10980.

## Topology

| Node  | Kind          | AS    | Role                                                  |
| ----- | ------------- | ----- | ----------------------------------------------------- |
| edge1 | vJunos-router | 65200 | advertises 192.168.99.0/24 (static discard) to pe1    |
| pe1   | vJunos-switch | 65100 | VRF TENANT-A, eBGP to edge1; originates type 5 routes |
| pe2   | vJunos-switch | 65000 | imports pe1's type 5 routes into its VRF TENANT-A     |

- edge1 ge-0/0/0 (10.99.0.1/31) -- pe1 ge-0/0/1 (10.99.0.0/31, in TENANT-A)
- pe1 ge-0/0/0 (10.0.12.0/31) -- pe2 ge-0/0/0 (10.0.12.1/31)

pe1 and pe2 run iBGP, `family evpn signaling` only, between their loopbacks
(10.255.0.1 and 10.255.0.2), which they reach by static routes. pe1's global
AS is 65100; its EVPN group has `local-as 65000`, pe2's AS. TENANT-A on both
PEs has `ip-prefix-routes` (VXLAN, VNI 5000) and `vrf-target
target:65000:10`. pe1 sends edge1 nothing. Every session is expected up.

## What the device does

vJunos-switch 25.4R1.12. pe1 originates `5:10.255.0.1:10::0::192.168.99.0::24`:

- In its own bgp.evpn.0 the EVPN entry has `AS path: 65200 I`, the path of
  the eBGP route, without pe1's AS
  (`show/pe1/show_route_table_bgp.evpn.0_extensive_|_display_json.txt`).
- It advertises the route to pe2 with `AS path: 65100 65200 I`: pe1's
  global AS is prepended only when the route is sent
  (`show/pe1/show_route_advertising-protocol_bgp_10.255.0.2_table_bgp.evpn.0_extensive_|_display_json.txt`,
  and the "Advertised metrics" of the extensive entry).
- pe2 holds `65100 65200 I`
  (`show/pe2/show_route_table_bgp.evpn.0_extensive_|_display_json.txt`).

For pe1's connected 10.99.0.0/31 the originated entry has an empty path
(`AS path: I`), and pe2 receives it with an empty path.

`show route | display json` prints no AS path for an entry the device
originates, so the lab collects `show route table bgp.evpn.0 extensive |
display json` (see `checks.yaml`), from which `test_evpn_rib_routes` reads the
originated entries' AS paths.

## What Batfish does

Batfish's evpnRib on pe1 has `65100 65200` for the originated route: the
advertised path, not the one the device holds (batfish/batfish#10980). Its
path on pe2 matches the device. See `validation/sickbay.yaml`.
