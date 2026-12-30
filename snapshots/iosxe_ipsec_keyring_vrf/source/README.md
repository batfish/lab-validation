# iosxe_ipsec_keyring_vrf

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE 17.3.8)
joined by three route-based IKEv1 IPsec tunnels. The lab is for
batfish/batfish#8104: an ISAKMP profile in one VRF (`vrf Sales`) that
uses a keyring defined in another VRF (`crypto keyring Keyring-Sales vrf
Internet`), the usual front-door VRF design, for which Batfish reported
"Cannot find keyring Keyring-Sales for ISAKMP profile IKE-Sales". The
issue's keyring holds pre-shared keys for several peers, and its ISAKMP
profile has a `match identity` line for each; the lab has that case too.

```text
  r1 Gi2 10.0.12.1/30 (vrf Internet) ------------- 10.0.12.2/30 Gi2 r2
     Tunnel0 192.168.0.1/30 (vrf Sales) <==IPsec==> 192.168.0.2/30 Tunnel0
  r1 Gi3 10.0.21.1/30 (global) ------------------- 10.0.21.2/30 Gi3 r2
     Tunnel1 192.168.1.1/30 (global) <==IPsec==> 192.168.1.2/30 Tunnel1
  r1 Gi4 10.0.13.1/30 (vrf Internet) ------------- 10.0.13.2/30 Gi4 r2
     Tunnel2 192.168.2.1/30 (vrf Sales) <==IPsec==> 192.168.2.2/30 Tunnel2
```

All three tunnels use the same IKEv1 phase 1 (`crypto isakmp policy 10`:
AES-256, pre-shared key, DH group 14) and the same phase 2 (ESP AES-256
SHA-HMAC, tunnel mode, `set pfs group14`), with `tunnel protection ipsec
profile` and `set isakmp-profile`. They differ in their VRFs and
keyrings:

- Tunnel0 is in inside VRF `Sales` and is carried over front-door VRF
  `Internet` (`tunnel vrf Internet`, source Gi2 in vrf Internet). Its
  ISAKMP profile `IKE-Sales` has `vrf Sales`, `keyring Keyring-Sales`
  and `match identity address <peer> 255.255.255.255 Internet`; the
  keyring is `crypto keyring Keyring-Sales vrf Internet` with one
  pre-shared key, for the peer.
- Tunnel2 is the same over Gi4, with profile `IKE-Multi` and keyring
  `Keyring-Multi vrf Internet` laid out as in the issue: the keyring has
  a pre-shared key for the peer and for two more addresses, and the
  profile has a `match identity` line for each of the three. The two
  more are other peers that the lab does not have, and they differ
  between the routers, as two sites' other peers would: r1 lists
  203.0.113.11 and .12, r2 lists 203.0.113.21 and .22, each with its own
  keys. The peer's entries come first.
- Tunnel1, the control, is in the global table, and its profile
  `IKE-Global` and keyring `Keyring-Global` have no VRF.

r1 (AS 65001) and r2 (AS 65002) peer over eBGP on each tunnel's
addresses: in vrf Sales on Tunnel0 (192.168.0.N) and Tunnel2
(192.168.2.N), and in the global table on Tunnel1 (192.168.1.N). Each
router originates Loopback0 (10.255.0.N/32, global), Loopback1
(10.255.1.N/32, vrf Sales) and Loopback2 (10.255.2.N/32, vrf Sales), and
by outbound prefix lists sends Loopback1 only over Tunnel0 and Loopback2
only over Tunnel2. The physical links carry no routing protocol. A
session is Established, and the peer's loopback is in the RIB, only while
that tunnel's IPsec SA is up.

The pre-shared keys in `configs/` are lab-only values; IOS-XE prints them
in `show running-config`.

## What the device does

IOS-XE finds each keyring for its profile, the VRF keyrings included,
and brings up all three tunnels: `show crypto session detail` shows
Tunnel0 on profile IKE-Sales and Tunnel2 on IKE-Multi, both with `fvrf:
Internet ivrf: Sales`, and Tunnel1 on IKE-Global. All six eBGP sessions
are Established, and each router has the peer's Loopback1 in vrf Sales
via 192.168.0.N, its Loopback2 in vrf Sales via 192.168.2.N, and its
Loopback0 in the global table via 192.168.1.N.

`checks.yaml` waits for all six sessions and all six loopback routes, so
it also waits for all three tunnels. No session in the lab stays down by
design.

## Results

Batfish finds each keyring for its ISAKMP profile, the keyrings in vrf
Internet included, and reports no "Cannot find keyring" red flag
(`validation/parse_warnings.yaml` is `strict`). It brings up Tunnel0 and
Tunnel1, their eBGP sessions and the Loopback1 and Loopback0 routes, as
the device does.

Batfish keeps only the last `pre-shared-key` of a keyring and the last
`match identity` of an ISAKMP profile (batfish/batfish#10784). For
Tunnel2 it compares r1's key for 203.0.113.12 with r2's key for
203.0.113.22, reports the tunnel as `IKE_PHASE1_KEY_MISMATCH`, has no
eBGP session on 192.168.2.N, and lacks the peer's Loopback2 route in vrf
Sales on both routers.

Batfish also reports `tunnel vrf Internet` as unrecognized syntax
(batfish/batfish#10785).

Sickbayed:

- r1, r2 main RIB and BGP RIB: the peer's Loopback2 route over Tunnel2
  (batfish/batfish#10784).
- r1, r2 recognized lines: `tunnel vrf Internet`
  (batfish/batfish#10785).

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_ipsec_keyring_vrf --collected-dir collected --snapshots-dir snapshots
```
