# eos_virtual_source_nat

Arista EOS `ip address virtual source-nat`: the source address of a BGP
session from an SVI that has only `ip address virtual`
(batfish/batfish#10811). The lab `eos_ip_address_virtual_source_nat` covers
parsing of the lines (batfish/batfish#10774).

## Topology

```
                     VRF BLUE, VLAN 10, 10.0.0.0/24
  r1 Ethernet1 (access VLAN 10) ------------------ eth1 h1 10.0.0.10/24
  Vlan10: ip address virtual 10.0.0.1/24 (no other address)
  Loopback1 192.0.2.1/32 (VRF BLUE)
```

- r1 (cEOS 4.36.0.1F) has VRF BLUE. Its SVI Vlan10 is in BLUE and has
  only `ip address virtual 10.0.0.1/24`, with virtual MAC
  001c.7300.0999.
- r1 has the global lines

  ```
  ip address virtual source-nat vrf BLUE address 10.255.1.1
  ip address virtual source-nat vrf UNDEF address 10.255.9.1
  ip address virtual source-nat address 10.255.0.1
  ipv6 address virtual source-nat vrf BLUE address 2001:db8:ff:1::1
  ipv6 address virtual source-nat address 2001:db8:ff::1
  ```

  UNDEF is not a defined VRF. Only the VRF BLUE IPv4 line is exercised;
  the others are there to show that EOS accepts and keeps them.

- r1 (AS 65001, VRF BLUE) peers with 10.0.0.10. h1 (FRR, AS 65002) peers
  with 10.255.1.1, r1's source-nat address, which it reaches by a static
  route via 10.0.0.1. r1 announces 192.0.2.1/32 and h1 198.51.100.0/24.

## What the device does

EOS accepts all five source-nat lines and keeps them in
`show running-config`, printed right after `ip virtual-router
mac-address` (`configs/r1/show_running-config.txt`). No source-nat
address is in `show interfaces` or `show ip route vrf all`.

r1's BGP session out of Vlan10 in VRF BLUE leaves with source address
10.255.1.1. r1 reports its end of the BGP session as 10.0.0.1
(`updateSource` in `show/r1/show_ip_bgp_neighbors_vrf_all_|_json.txt`),
while h1 sees the session come from 10.255.1.1, and it is Established
(`show/h1/vtysh_-c_'show_bgp_vrf_all_summary_json'.txt`). h1 has
192.0.2.1/32 via 10.0.0.1, and r1 has 198.51.100.0/24 via 10.0.0.10 in
VRF BLUE. With the VRF BLUE source-nat line removed, the session does
not come up (r1 stays in Connect, h1 in Active).

## What Batfish should show

Batfish should recognize the five source-nat lines
(`validation/parse_warnings.yaml`, `test_recognized_lines` on r1), and
should bring up the session between r1 and h1, so that h1's main and
BGP RIBs hold 192.0.2.1/32 and r1's VRF BLUE holds 198.51.100.0/24
(`test_main_rib_routes` and `test_bgp_rib_routes` on h1 and r1). A model
that sources r1's session from 10.0.0.1 finds no peer for h1's
10.255.1.1 and has neither route.

`checks.yaml` checks the session from h1's side only: on EOS
`bgp_peer_established` reads `show ip bgp summary`, which has only the
default VRF. r1's learned route in VRF BLUE is checked instead.

Links use MTU 1500 rather than containerlab's default 9500, so that the
FRR interface MTU matches what Batfish assumes.
