# junos_logical_tunnel_peer_unit

Tests Junos logical tunnel (`lt-`) interfaces joined by `peer-unit`
(batfish/batfish#4850). Two units of one `lt-` interface, each naming the
other as its `peer-unit`, are the two ends of a point-to-point link inside
the router. Putting one end in a routing instance connects that instance
to the master instance, with no physical link.

## Topology

One vJunos-router, `dut`.

| Unit          | Instance              | Address         | Peer unit |
| ------------- | --------------------- | --------------- | --------- |
| `lt-0/0/10.0` | master                | `10.0.12.0/31`  | 1         |
| `lt-0/0/10.1` | `VR` (virtual-router) | `10.0.12.1/31`  | 0         |
| `lo0.0`       | master                | `10.255.0.1/32` |           |
| `lo0.1`       | `VR`                  | `10.255.1.1/32` |           |

`chassis fpc 0 pic 0 tunnel-services bandwidth 1g` creates `lt-0/0/10`.
Both units use `encapsulation ethernet`. Each instance runs OSPF area 0 on
its `lt-` unit (`interface-type p2p`) and its loopback (passive).

`ge-0/0/0` is cabled to `ge-0/0/1` of the same node and has no
configuration. It is there only because vJunos-router's virtual FPC does
not come online without a data port, and `lt-0/0/10` exists only once
FPC 0 is online. No session runs on it.

## What the device does

The two `lt-` units form an OSPF adjacency between the master instance
and `VR`, as two routers on a link would:

- `inet.0` has `10.255.1.1/32` (VR's loopback), OSPF, via `10.0.12.1` on
  `lt-0/0/10.0`.
- `VR.inet.0` has `10.255.0.1/32` (master's loopback), OSPF, via
  `10.0.12.0` on `lt-0/0/10.1`.

`checks.yaml` checks that `lt-0/0/10` is up and that both routes are
present with those next hops.

`show interfaces` gives `lt-0/0/10` a speed of `1000mbps`. The
tunnel-services bandwidth here is `1g`; the lab does not show whether the
speed follows that setting.

On this platform the tunnel-services PIC's port is 10: the device names
the logical tunnel `lt-0/0/10`, and also creates `ip-`, `mt-`, `pd-`,
`pe-`, `ud-`, `ut-` and `vt-0/0/10`, which no configuration mentions.
