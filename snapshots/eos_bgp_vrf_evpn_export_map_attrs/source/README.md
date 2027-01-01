# eos_bgp_vrf_evpn_export_map_attrs

Arista cEOS lab for what a BGP VRF's EVPN export route-map does to the
route targets, communities, MED, AS path, and next hop of the Type-5 routes
it originates. EOS applies the map's route target and community sets, and
ignores its `set metric`, `set as-path`, and `set ip next-hop`. Batfish's
`match extcommunity` in the map sees the configured export route targets,
which EOS's does not (batfish/lab-validation#886).

The map is applied in the VRF:

```
router bgp 65101
   vrf EXP
      route-target export evpn 1:1
      route-target export evpn 2:2
      route-target export evpn route-map RM-EVPN-EXPORT-EXP
```

It is a companion to `eos_bgp_vrf_evpn_rt_route_map`, which shows where
EOS applies the map, that it can deny a route, and that it can set origin
and local preference. There, every exported route starts with no MED and
an empty AS path. Here each route has MED 50 before the map, and two have
an AS path from a CE.

Built with cEOS-lab 4.37.1F; the collected data is from x86_64.

## Topology

```
   ce1 (AS 65110)          leaf1 (AS 65101)                 leaf2 (AS 65102)
   Et1 10.1.1.1/31 ------- Et2 10.1.1.0/31 (VRF EXP)
                           Et1 10.0.0.0/31 --------------- Et1 10.0.0.1/31
                           Lo0 10.255.0.1 (EVPN peering)    Lo0 10.255.0.2
                           Lo1 10.254.0.1 (VTEP)            Lo1 10.254.0.2
```

- eBGP IPv4 on Ethernet1 carries the underlay (Loopback0 and Loopback1).
- eBGP EVPN between the Loopback0 addresses (multihop), with
  `send-community` (standard and extended), carries the Type-5 routes.
- leaf1 VRF EXP (L3 VNI 10100) has static export route targets 1:1 and
  2:2 and the export map `RM-EVPN-EXPORT-EXP`. Its loopbacks 10.1.0.1-7,
  10.1.0.10 and 10.1.0.11 are redistributed with `RM-EXP-CONNECTED`, which
  sets MED 50 and community 100:99. ce1 sends 10.1.0.8/32 and 10.1.0.9/32
  over eBGP in VRF EXP with MED 50 (AS path `65110`, no community).
- leaf1 VRF NORT (L3 VNI 10200) has an RD, a static import route target
  41:41 and the export map `RM-EVPN-EXPORT-NORT` (`set extcommunity rt
40:40`), but no static export route target. Its loopback 10.2.0.1/32 is
  redistributed.
- leaf2 has one VRF per route target: RT1, RT2, RT20 and RT40 import 1:1,
  2:2, 20:20 and 40:40 and export nothing. The VRFs a route is installed in
  show the route targets it carries. Each has a loopback of its own: on EOS
  a VRF with no interface imports no EVPN routes.

## What the device does

Clause of `RM-EVPN-EXPORT-EXP` that matches each prefix (by a prefix-list),
and what EOS 4.37.1F did. "Before the map" is leaf1's VRF EXP route: MED
50, and community 100:99 for the redistributed ones.

| Prefix             | Clause                                                       | leaf1 Type-5 route                                                                                                                               | Installed at leaf2 in                      |
| ------------------ | ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------ |
| 10.1.0.1/32        | `set extcommunity rt 20:20`                                  | RT 20:20 only: the map replaces 1:1 and 2:2                                                                                                      | RT20                                       |
| 10.1.0.2/32        | `set extcommunity rt 20:20 additive`                         | RT 1:1, 2:2, 20:20                                                                                                                               | RT1, RT2, RT20                             |
| 10.1.0.3/32        | `set extcommunity rt 1:1 delete`                             | RT 2:2 only                                                                                                                                      | RT2                                        |
| 10.1.0.4/32        | `set community 100:4`                                        | community 100:4 (100:99 replaced); RT 1:1, 2:2                                                                                                   | RT1, RT2                                   |
| 10.1.0.5/32        | `set community 100:5 additive`                               | communities 100:5, 100:99; RT 1:1, 2:2                                                                                                           | RT1, RT2                                   |
| 10.1.0.6/32        | `match extcommunity` (rt 1:1) and `set local-preference 206` | no local preference 206: the clause does not match, so the map does not see the configured export route targets; the route takes the last clause | RT1, RT2                                   |
| 10.1.0.7/32        | `set metric 120`                                             | MED 50: ignored, the VRF route's MED is kept                                                                                                     | RT1, RT2, MED 50                           |
| 10.1.0.8/32 (ce1)  | `set metric 120`, `set as-path prepend 65113`                | MED 50, AS path `65110`: both ignored, kept                                                                                                      | RT1, RT2, AS path `65101 65110`, no MED    |
| 10.1.0.9/32 (ce1)  | `set as-path match all replacement 65114`                    | AS path `65110`: ignored, kept                                                                                                                   | RT1, RT2, AS path `65101 65110`            |
| 10.1.0.10/32       | `set ip next-hop 10.99.99.99`                                | sent with next hop 10.254.0.1: ignored                                                                                                           | RT1, RT2, next hop leaf1's VTEP 10.254.0.1 |
| 10.1.0.11/32       | `permit 110`, no `set` (control)                             | RT 1:1, 2:2, community 100:99, MED 50                                                                                                            | RT1, RT2                                   |
| 10.2.0.1/32 (NORT) | `set extcommunity rt 40:40`                                  | no Type-5 route is originated: with no static export route target, the VRF exports nothing, map or not                                           | nowhere (RT40 is empty)                    |

leaf2 has no MED on ce1's routes: EOS does not send a MED learned from
one eBGP neighbor to another. leaf1's own EVPN table shows the MED of each
Type-5 route after the map.

So on EOS 4.37.1F the export map can replace, add or delete route targets
and replace or add standard communities, but its `match extcommunity` does
not see the configured export route targets. `set metric`, `set as-path`
and `set ip next-hop` in it are ignored, and the Type-5 route keeps the
VRF route's MED and AS path. A VRF without a static export route target
originates no Type-5 route, even when its export map would give it one.

Every line of the configs was accepted.

## Checks

`checks.yaml` checks the underlay, EVPN and CE sessions, the VTEP routes,
ce1's routes in leaf1's VRF EXP, and the Type-5 routes installed at leaf2
for the control prefix, ce1's prefixes and one prefix of each route-target
case. leaf2's VRF RT40 stays empty by design.

## Building

`source/` holds the build inputs. The lab was deployed with containerlab
on Docker, on an x86_64 Linux host with the image `ceos:4.37.1F`.
`lab_builder` ran on that host to deploy it, check it against
`checks.yaml`, collect the show data and build the snapshot.
