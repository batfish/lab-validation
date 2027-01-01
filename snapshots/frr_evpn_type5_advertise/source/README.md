# frr_evpn_type5_advertise

Tests how FRR originates EVPN type-5 (IP prefix) routes from a VRF with
`advertise ipv4 unicast [route-map NAME]` under the VRF's `address-family
l2vpn evpn`, and how the other leaf imports them into its VRF
(batfish/batfish#10960).

## Topology

Two containerlab `frr` nodes (FRR 10.7.1), each a VXLAN EVPN leaf, joined by
one eBGP session that carries IPv4 unicast (the VTEP loopbacks) and L2VPN
EVPN.

| Node | AS    | eth1         | VTEP (lo)  |
| ---- | ----- | ------------ | ---------- |
| r1   | 65101 | 10.0.12.0/31 | 10.255.0.1 |
| r2   | 65102 | 10.0.12.1/31 | 10.255.0.2 |

Both have VRF BLUE (L3 VNI 104001) and VRF RED (L3 VNI 104002). The
topology's `exec` lines create the VRFs and, as on Cumulus Linux, a
VLAN-aware bridge named `bridge` with one VXLAN device and one SVI per L3
VNI (`vxlan104001`/`vlan4001`, `vxlan104002`/`vlan4002`). FRR's running
config does not print these, so `checks.yaml` collects `ip -d -j link show`
and `bridge -j vlan show`, and the snapshot's interfaces section declares
what they print. Each VRF's prefixes are static blackhole routes,
redistributed into the VRF's BGP instance.

r1 advertises from BLUE through `RM-EXPORT` and from RED through
`RM-UNDEFINED`, which is not defined. r2 advertises from BLUE with a bare
`advertise ipv4 unicast`.

| r1 VRF | Prefix         | RM-EXPORT entry                                                                         |
| ------ | -------------- | --------------------------------------------------------------------------------------- |
| BLUE   | 192.0.2.0/26   | permit 10: `set metric 50`, `set community 65101:10`, `set as-path prepend 65101 65101` |
| BLUE   | 192.0.2.64/26  | deny 20                                                                                 |
| BLUE   | 192.0.2.128/26 | permit 30: `set extcommunity rt 65101:999`                                              |
| BLUE   | 192.0.2.192/26 | none (falls off the end of the route-map)                                               |
| RED    | 203.0.113.0/26 | (RM-UNDEFINED)                                                                          |

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format, the only form in which Batfish reads FRR
outside SONiC.

## Results

- r2 imports 192.0.2.0/26 into BLUE with MED 50, community 65101:10 and AS
  path `65101 65101 65101`: every `set` line of the permit entry applies
  to the type-5 route.
- 192.0.2.64/26 (deny 20) and 192.0.2.192/26 (no entry matches) are not
  advertised, and r2 has neither in BLUE.
- 192.0.2.128/26 is advertised with route targets 65101:999 and
  65101:104001: `set extcommunity rt` adds to the VRF's route target and
  does not replace it, and r2 imports the route into BLUE. r2's
  `show/r2/vtysh_-c_'show_bgp_l2vpn_evpn_route_type_prefix'.txt` shows the
  route targets of the route it received, and a `command_output` check in
  `checks.yaml` requires both on that route. r2 would import the route into
  BLUE by its VRF route target alone, so the imported VRF route does not
  show what the `set` line did.
- The undefined route-map filters nothing: r2 imports 203.0.113.0/26 into
  RED.
- r1 imports r2's 198.51.100.0/26 into BLUE. The routes are imported
  across the eBGP session although each leaf's auto-derived route target
  has its own AS (65101:104001, 65102:104001).
- An imported route's next hop is the other leaf's VTEP, onlink through the
  VRF's SVI (`via 10.255.0.1, vlan4001 onlink`).

Every session in the lab is meant to come up; `checks.yaml` checks each
session and each imported route.
