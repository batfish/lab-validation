# iosxe_ipsec_no_pfs

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE 17.3.8)
joined by two route-based IPsec tunnels. The lab is for
batfish/batfish#10702: two IPsec peers whose phase-2 policies both leave
perfect forward secrecy (PFS) off.

```text
  r1 Gi2 10.0.12.1/30 ------------------------- 10.0.12.2/30 Gi2 r2
     Tunnel0 192.168.0.1/30 <==IPsec, no PFS==> 192.168.0.2/30 Tunnel0
  r1 Gi3 10.0.21.1/30 ------------------------- 10.0.21.2/30 Gi3 r2
     Tunnel1 192.168.1.1/30 <==IPsec, PFS 14==> 192.168.1.2/30 Tunnel1
```

Both tunnels use the same IKEv1 phase 1 (`crypto isakmp policy 10`:
AES-256, pre-shared key, DH group 14) and the same ESP transform set
(`esp-aes 256 esp-sha-hmac`, tunnel mode), and are `tunnel mode ipsec ipv4`
with `tunnel protection ipsec profile`. They differ only in the profile:

- Tunnel0 uses profile `NOPFS`, which has no `set pfs` on either router.
  This is the case in the issue.
- Tunnel1 uses profile `PFS`, with `set pfs group14` on both routers. It
  is the control: the same tunnel with PFS configured to match.

r1 (AS 65001) and r2 (AS 65002) peer over eBGP on each tunnel's
addresses (192.168.0.N on Tunnel0, 192.168.1.N on Tunnel1). Each router
originates Loopback0 (10.255.0.N/32) and Loopback1 (10.255.1.N/32) and, by
an outbound prefix list, sends Loopback0 only to its Tunnel0 peer and
Loopback1 only to its Tunnel1 peer. The physical links carry no routing
protocol. A session is Established, and the peer's loopback is in the
RIB, only while that tunnel's IPsec SA is up.

The pre-shared keys in `configs/` are lab-only values; IOS-XE prints them
in `show running-config`.

## What the device does

IOS-XE negotiates phase 2 on both tunnels. With neither side proposing
PFS, the Tunnel0 SA comes up without PFS (`show crypto ipsec sa` shows
`PFS (Y/N): N, DH group: none` on Tunnel0 and `PFS (Y/N): Y, DH group:
group14` on Tunnel1). Both eBGP sessions are Established, and each router
has the other's loopbacks through their tunnels:

```text
B        10.255.0.2 [20/0] via 192.168.0.2, ...
B        10.255.1.2 [20/0] via 192.168.1.2, ...
```

`checks.yaml` waits for all four sessions and all four loopback routes,
so it also waits for both tunnels. No session in the lab stays down by
design.

## Results

Batfish's `ipsecSessionStatus` reports the Tunnel0 sessions as
`IPSEC_PHASE2_FAILED`: it takes the intersection of the two phase-2
policies' PFS groups and fails negotiation when that is empty, which it
also is when neither side configures PFS. It then has no layer-3 edge on
Tunnel0, the eBGP sessions on 192.168.0.N are not established, and it has
no route to the peer's Loopback0. Tunnel1, its session and the Loopback1
routes are as on the device.

Sickbayed:

- r1, r2 main RIB and BGP RIB: the peer's Loopback0 route over Tunnel0
  (batfish/batfish#10702).

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_ipsec_no_pfs --collected-dir collected --snapshots-dir snapshots
```
