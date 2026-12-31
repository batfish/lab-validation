# eos_evpn_bundle_imet_per_vni

Arista cEOS lab for batfish/batfish#10846: an EVPN `vlan-aware-bundle`
that carries two VLANs, and so two VNIs, under one route distinguisher.

## Topology

```
leaf1 ---[Ethernet1]---[Ethernet1]--- leaf2      iBGP AS 65000, EVPN over Loopback0
  Loopback0 10.255.0.1/32               Loopback0 10.255.0.2/32
  Ethernet1 10.0.0.0/31                 Ethernet1 10.0.0.1/31
  bundle B, rd 10.255.0.1:1             bundle B, rd 10.255.0.2:1
    vlan 10,20                            vlan 10
```

leaf1 maps VLAN 10 to VNI 10010 and VLAN 20 to VNI 10020 in Vxlan1. leaf2
has only VLAN 10 (VNI 10010). Both use head-end replication with the flood
list learned from EVPN. The underlay is one static route to the peer's
loopback.

## What the device does

- **One type 3 (IMET) route per VNI, not per RD.** leaf1 originates two
  type 3 routes under its one RD `10.255.0.1:1`:
  `RD: 10.255.0.1:1 imet 10010 10.255.0.1` and
  `RD: 10.255.0.1:1 imet 10020 10.255.0.1`. They differ only in the
  Ethernet tag, which EOS sets to the VNI (`eti` in
  `show bgp evpn | json`). leaf2 holds both. leaf2 originates one,
  for VNI 10010, because it has no VNI 10020.
- **The flood list of a VNI holds only VTEPs that sent a type 3 route for
  that VNI.** leaf1 floods VLAN 10 (VNI 10010) to 10.255.0.2 and VLAN 20
  (VNI 10020) to no VTEP, because leaf2 sent no type 3 route for VNI 10020. leaf2 floods VLAN 10 to 10.255.0.1.

`show vxlan flood vtep | json` lists only the VLANs that flood to at
least one VTEP. A VLAN it does not list floods to none.

## Tests that show batfish/batfish#10846

- `test_evpn_rib_routes`: the device's EVPN RIB has two type 3 routes for
  10.255.0.1/32 under RD 10.255.0.1:1, one per VNI.
- `test_vxlan_vni_properties`: each L2 VNI's flood list, against
  `show vxlan vni | json` and `show vxlan flood vtep | json`.

`checks.yaml` waits for the EVPN session, the three type 3 routes on each
leaf, and each leaf's flood list for VLAN 10. No session in this lab is
meant to stay down.
