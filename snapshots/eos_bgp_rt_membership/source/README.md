# eos_bgp_rt_membership

What BGP RT-constraint (RFC 4684, `address-family rt-membership`) changes
in an EVPN fabric. The lab ran on cEOS-lab 4.37.1F (arm64), not the
4.36.0.1F that other upstream labs use.

The fabric is AVD-style eBGP. spine1 (AS 65001) is the EVPN route server
and has no VRFs. leaf1 (AS 65101) and leaf2 (AS 65102) are VTEPs. The
underlay runs on the point-to-point links and the overlay runs between
Loopback0 addresses. See `topology.clab.yml`.

The `rt-membership` block is rendered the way AVD renders it with
`evpn_overlay_bgp_rtc`. Every node activates the `EVPN-OVERLAY-PEERS` peer
group. Only the route server (`evpn_role: server`) also sets
`default-route-target only`:

    spine1:  neighbor EVPN-OVERLAY-PEERS activate
             neighbor EVPN-OVERLAY-PEERS default-route-target only
    leafs:   neighbor EVPN-OVERLAY-PEERS activate

Each leaf redistributes one loopback per VRF as an EVPN Type-5 route. The
prefix identifies the route:

| Route       | Origin | VRF | RT      | Imported by  |
| ----------- | ------ | --- | ------- | ------------ |
| 10.1.1.1/32 | leaf1  | A   | 65000:1 | leaf1, leaf2 |
| 10.1.2.1/32 | leaf1  | B   | 65000:2 | leaf1 only   |
| 10.2.1.1/32 | leaf2  | A   | 65000:1 | leaf1, leaf2 |
| 10.2.3.1/32 | leaf2  | C   | 65000:3 | leaf2 only   |

Results (`show bgp evpn`):

| Node   | Has                          | Lacks    |
| ------ | ---------------------------- | -------- |
| spine1 | all four                     | -        |
| leaf1  | 10.1.1.1, 10.1.2.1, 10.2.1.1 | 10.2.3.1 |
| leaf2  | 10.1.1.1, 10.2.1.1, 10.2.3.1 | 10.1.2.1 |

- **Leafs send the route server everything.** spine1's `default-route-target`
  advertises the default membership (RT 0/0) to each leaf. spine1 imports
  nothing, yet it receives all four routes.
- **The route server sends a leaf only what it imports.** Each leaf
  advertises a membership for each of its import RTs. spine1 sends it only
  the routes that carry one of them.
- **`only` stops spine1 from passing memberships on.** Each leaf's
  `show bgp rt-membership` lists just spine1's RT 0/0. It does not list the
  other leaf's RTs.
- **Without RT-constraint, each leaf keeps all four routes.** This was a
  second capture of the same lab, after `no address-family rt-membership`
  on every node, and it is not part of this snapshot. A leaf keeps routes
  it does not import in `show bgp evpn`. So the missing route comes from
  RT-constraint alone. (On spine1, `no address-family rt-membership` left
  `neighbor EVPN-OVERLAY-PEERS default-route-target only` in the running
  config. With no `activate`, the session does not negotiate it.)
- **The data plane does not change.** The missing routes carry RTs that the
  leaf does not import, so the VRF and main RIBs are the same with
  RT-constraint on or off.

`checks.yaml` checks that the underlay is up and that VRF A on each leaf
imports the other leaf's loopback.

## Build

Built with `lab_builder`, running containerlab on Podman on macOS (arm64),
not EC2.

- spine1's startup config came up without the Management0 address that
  containerlab injects. It was set by hand, to the address containerlab
  assigned, before collection.
- The lab was destroyed before `build-snapshot` ran. The snapshot was built
  by calling `lab_builder.snapshot.build_snapshot` with the nodes listed in
  `topology.clab.yml`.
