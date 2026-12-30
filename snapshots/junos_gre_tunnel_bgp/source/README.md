# junos_gre_tunnel_bgp

Tests a Junos GRE tunnel (`gr-` interface) carrying an eBGP session
(batfish/batfish#7061).

## Topology

Two vJunos-routers, `r1` and `r2`, cabled `ge-0/0/0` to `ge-0/0/0`.

| Node | AS    | `ge-0/0/0`     | `lo0.0` (tunnel source) | `gr-0/0/10.101` | Advertised by BGP |
| ---- | ----- | -------------- | ----------------------- | --------------- | ----------------- |
| `r1` | 10123 | `10.0.12.0/31` | `1.1.1.1/32`            | `10.1.2.3/31`   | `192.0.2.1/32`    |
| `r2` | 10122 | `10.0.12.1/31` | `2.2.2.2/32`            | `10.1.2.2/31`   | `198.51.100.2/32` |

`chassis fpc 0 pic 0 tunnel-services bandwidth 1g` creates `gr-0/0/10`
(on this platform the tunnel-services port is 10). Unit 101 on each
router has `tunnel source` its own loopback and `tunnel destination` the
other's, with `clear-dont-fragment-bit`, `allow-fragmentation` and
`family inet mtu 1476`, as in the configuration the issue reports.

Each router has a static route to the other's loopback (the tunnel
destination) via `ge-0/0/0`, so the tunnel's outer packets go over the
cable and not into the tunnel. The tunnel's own endpoints are not
advertised by BGP. The eBGP session (group `GRE`) runs between the
tunnel addresses `10.1.2.3` and `10.1.2.2`; each side exports only its
second loopback address.

## What the device does

The GRE tunnel comes up and the eBGP session over it is Established:

- `r1`'s `inet.0` has `198.51.100.2/32`, BGP, via `10.1.2.2` on
  `gr-0/0/10.101`.
- `r2`'s `inet.0` has `192.0.2.1/32`, BGP, via `10.1.2.3` on
  `gr-0/0/10.101`.

`checks.yaml` checks that `gr-0/0/10` is up on both routers, that both
BGP sessions are Established, and that both routes are present with
those next hops. No session in the lab is meant to stay down.
