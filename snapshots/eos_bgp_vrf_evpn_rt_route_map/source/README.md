# eos_bgp_vrf_evpn_rt_route_map

Arista cEOS lab for the route-map form of a BGP VRF's route targets:

```
router bgp 65101
   vrf BLUE
      route-target import evpn 10:10
      route-target export evpn 10:10
      route-target import evpn route-map <RM>
      route-target export evpn route-map <RM>
```

Two leaves exchange EVPN Type-5 routes for VRFs BLUE and GREEN. Each
prefix tests one case and leaves a distinct value (presence, MED,
local preference, origin or AS path) in a RIB that the tests compare.

Built with cEOS-lab 4.37.1F, not the 4.36.0.1F of the other EOS labs;
the collected data is from x86_64.

## Topology

```
   leaf1 (AS 65101)                        leaf2 (AS 65102)
   Lo0 10.255.0.1 (EVPN peering)           Lo0 10.255.0.2 (EVPN peering)
   Lo1 10.254.0.1 (VTEP)                   Lo1 10.254.0.2 (VTEP)
   Et1 10.0.0.0/31 ----------------------- Et1 10.0.0.1/31

   vrf BLUE  L3VNI 10010, RT 10:10         vrf BLUE  L3VNI 10010, RT 10:10
   vrf GREEN L3VNI 10030, RT 30:30         vrf GREEN L3VNI 10030, RT 30:30
```

- eBGP IPv4 on Ethernet1 carries the underlay (Loopback0 and Loopback1).
- eBGP EVPN between the Loopback0 addresses (multihop) carries the
  Type-5 routes, with `send-community` (standard and extended).
- Every VRF has static import and export route targets and
  `redistribute connected`. Each tenant prefix is a /32 VRF loopback.

Maps under test:

- leaf1 VRF BLUE: `route-target export evpn route-map RM-EVPN-EXPORT-BLUE`
  - `deny 10` 10.11.1.1/32
  - `permit 20` 10.12.1.1/32, `set metric 120`
  - `permit 30` 10.13.1.1/32, `set as-path prepend 65113`,
    `set local-preference 333`, `set origin incomplete`
  - `permit 40` (everything else)
- leaf1 VRF BLUE: `route-target import evpn route-map
RM-EVPN-IMPORT-BLUE-UNDEFINED`, a route-map that is not defined.
- leaf2 VRF BLUE: `route-target import evpn route-map RM-EVPN-IMPORT-BLUE`
  - `deny 10` 10.14.1.1/32
  - `permit 20` 10.15.1.1/32, `set local-preference 200`, `set metric 215`
  - `permit 30` 10.31.1.1/32, `set local-preference 300`
  - `permit 40` (everything else)
- leaf2 VRF GREEN: `route-target export evpn route-map
RM-EVPN-EXPORT-GREEN-UNDEFINED`, a route-map that is not defined.

## What the device does

| Prefix (origin)                      | Case                                                                                    | Device result                                                                                                              |
| ------------------------------------ | --------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| 10.11.1.1/32 (leaf1 BLUE)            | export map denies                                                                       | no Type-5 route on either leaf; absent from leaf2 BLUE                                                                     |
| 10.12.1.1/32 (leaf1 BLUE)            | export map `set metric 120`                                                             | ignored: leaf2 BLUE has MED 0                                                                                              |
| 10.13.1.1/32 (leaf1 BLUE)            | export map sets origin, local-pref, AS-path prepend                                     | origin incomplete on both leaves; local-pref 333 on leaf1's own Type-5 route; prepend ignored: AS path at leaf2 is `65101` |
| 10.14.1.1/32 (leaf1 BLUE)            | leaf2 import map denies                                                                 | in leaf2's EVPN table, absent from leaf2 BLUE                                                                              |
| 10.15.1.1/32 (leaf1 BLUE)            | leaf2 import map sets local-pref and MED                                                | leaf2 BLUE: local-pref 200, MED 215                                                                                        |
| 10.16.1.1/32 (leaf1 BLUE)            | catch-all `permit 40` on both maps                                                      | leaf2 BLUE: local-pref 100, MED 0                                                                                          |
| 10.31.1.1/32 (leaf1 GREEN, RT 30:30) | leaf2 BLUE import map permits it with local-pref 300, but BLUE does not import RT 30:30 | absent from leaf2 BLUE; in leaf2 GREEN with local-pref 100                                                                 |
| 10.21.2.2/32 (leaf2 BLUE)            | leaf1 BLUE import map is undefined                                                      | imported into leaf1 BLUE                                                                                                   |
| 10.32.2.2/32 (leaf2 GREEN)           | leaf2 GREEN export map is undefined                                                     | exported; in leaf1 GREEN                                                                                                   |

Semantics this shows, on EOS 4.37.1F:

- The export map runs when the VRF route becomes a Type-5 route. `deny`
  keeps the Type-5 route from being originated at all. `permit` can set
  origin, local preference and communities on it. It cannot change the
  MED or the AS path: `set metric` and `set as-path prepend` are ignored,
  and the Type-5 route keeps the VRF route's own MED and AS path.
- The import map runs only on routes that match an import route target.
  A route the map permits but that carries none of the VRF's import
  route targets is not imported. `deny` blocks the import. `permit` can
  set local preference, MED, origin and AS path.
- A route-map that is referenced but not defined permits everything, in
  both directions.

The export map setting communities, and the import map setting origin and
AS path, were checked by hand on arm64 and are not in the collected data.

Not covered here: `set extcommunity rt` in the export map. On EOS it
replaces the configured export route targets. Batfish does not apply
`set extcommunity rt` in Arista route-maps at all, and that is tracked
on its own.

## Checks

`checks.yaml` checks the underlay sessions, the VTEP routes, and one
Type-5 route installed in each VRF in each direction. The EVPN sessions
over Loopback0 have no check of their own: on EOS
`bgp_peer_established` reads `show ip bgp summary`, which lists only
IPv4 peers. The installed Type-5 routes show they are up.

## Building

`source/` holds the build inputs. The lab was deployed with containerlab
on Docker, on an x86_64 Linux host with the image `ceos:4.37.1F`.
`lab_builder` ran on that host to deploy it, check it against
`checks.yaml`, collect the show data and build the snapshot.
