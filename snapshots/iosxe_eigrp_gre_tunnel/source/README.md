# iosxe_eigrp_gre_tunnel

Whether Cisco IOS-XE (CSR1000v 17.03.08a, containerlab `cisco_csr1000v`)
forms an EIGRP adjacency between two GRE tunnel interfaces and learns
routes over it, for
[batfish/batfish#4090](https://github.com/batfish/batfish/issues/4090).

Two routers are joined by one link. Each has a GRE tunnel (`Tunnel1`,
default mode `gre ip`) to the other, sourced from that link. Classic-mode
EIGRP AS 1 runs on the tunnel and on Loopback0 only; the link that carries
the tunnel is not in EIGRP.

```text
          Gi2  10.0.12.0/24  underlay (not in EIGRP)
   r1 ----------------------------------------------- r2
          Tunnel1  10.1.1.0/24  GRE over Gi2, EIGRP AS 1
```

| Router | GigabitEthernet2 | Tunnel1     | Tunnel destination | Loopback0     |
| ------ | ---------------- | ----------- | ------------------ | ------------- |
| r1     | 10.0.12.1/24     | 10.1.1.1/24 | 10.0.12.2          | 10.255.0.1/32 |
| r2     | 10.0.12.2/24     | 10.1.1.2/24 | 10.0.12.1          | 10.255.0.2/32 |

The tunnels set `bandwidth 100000` and `delay 1000` so that the EIGRP
metric does not depend on the platform's defaults for a tunnel interface.

## What the device does

Each router forms an EIGRP neighbor on Tunnel1 (the other router's tunnel
address) and installs the other's Loopback0 as an EIGRP route out Tunnel1
with the other's tunnel address as next hop. Because EIGRP is not enabled
on GigabitEthernet2, the only way a router can hold the other's loopback
is over the tunnel, so the route in `show ip route` stands for the
adjacency. The tunnel's destination is reachable over the connected
underlay, so the tunnel does not recurse through itself.

The collected `show ip route` of each router holds the other's loopback
as `D 10.255.0.N/32 [90/409600] via 10.1.1.N, Tunnel1`: with the tunnel's
bandwidth of 100000 kb/s and delay of 1000 tens of us, plus the
loopback's 500, the metric is 256 * (100 + 1500) = 409600.

## Sickbay

None. Batfish forms the EIGRP adjacency over the GRE tunnels (its
`eigrpEdges` question lists `r1[Tunnel1]` and `r2[Tunnel1]`) and computes
both loopback routes with the device's next hop and metric, so every test
of the lab passes. The lab guards against the regression reported in
batfish/batfish#4090, in which tunnel adjacencies were dropped.

## Checks

There is no check type for an EIGRP adjacency. `checks.yaml` requires
GigabitEthernet2 and Tunnel1 up on both routers and, on each router, the
other's Loopback0, which can be learned only over the tunnel.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.
