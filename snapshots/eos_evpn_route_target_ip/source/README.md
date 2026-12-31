# eos_evpn_route_target_ip

Arista cEOS EVPN lab: two leaves exchange EVPN Type-5 (IP prefix) routes in
two VRFs whose route targets have an IPv4 address as their administrator.

Reference: batfish/batfish#10918, where Batfish gave such a route target the
type of a route target with a 4-byte AS as its administrator.

## Topology

```
   leaf1 (AS 65101)                       leaf2 (AS 65102)
   Lo0 10.255.0.1 (EVPN peering)          Lo0 10.255.0.2 (EVPN peering)
   Lo1 10.254.0.1 (VTEP)                  Lo1 10.254.0.2 (VTEP)
   Et1 10.0.0.0/31  -------------------   Et1 10.0.0.1/31
```

- eBGP on Ethernet1 carries the underlay (the Loopback0 and Loopback1
  addresses); an eBGP multihop session between the Loopback0 addresses
  carries EVPN, with `send-community`.
- Both leaves have the same two VRFs, each importing and exporting one
  route target with `route-target import|export evpn`, and
  `redistribute connected`:
  - V5, L3VNI 10015, route target `10.255.0.1:9`; Loopback15 is
    10.1.1.5/32 on leaf1 and 10.1.2.5/32 on leaf2.
  - V6, L3VNI 10016, route target `0.0.1.6:6`, an address whose 32-bit
    value (262) is below 65536; Loopback16 is 10.1.1.6/32 on leaf1 and
    10.1.2.6/32 on leaf2.
- Every session in the lab is meant to come up.

## What the device does

EOS sends each route target as the IPv4-address-specific extended community
(type 0x01, subtype 0x02, RFC 4360), which it prints as
`Route-Target-IP:10.255.0.1:9` and `Route-Target-IP:0.0.1.6:6`, also on the
routes it receives (`show/leaf2/show_bgp_evpn_detail_|_json.txt`). Each leaf
imports the other's routes by those route targets and installs them in V5
and V6.

## What the tests compare

`test_evpn_rib_routes` compares each Type-5 route's route targets. Batfish
writes the device's as `258:184483841L:9` and `258:262L:6`. It gives the
routes `514:184483841L:9` (the 4-byte-AS type) and `2:262:6` (the 2-byte-AS
type) instead, on both leaves; `validation/sickbay.yaml` records that.
Since both leaves are given the same wrong value, each still imports the
other's routes in Batfish, and the VRF route tables match the device's.

## Checks

`checks.yaml` checks both BGP sessions on each leaf, the VTEP addresses in
the default table, the four Type-5 routes installed in V5 and V6, and that
leaf2 receives the routes with `Route-Target-IP` route targets.
