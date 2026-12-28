# nxos_eigrp_metric_rib_scale

Tests how Cisco NX-OS 10.3(9) (N9Kv) uses the EIGRP `metric rib-scale`
setting to turn a route's EIGRP metric into its RIB metric
(batfish/batfish#8315).

## Topology

nxos1 and nxos2 are both Cisco NX-OS 10.3(9) (N9Kv). They run EIGRP AS 1
over two links, one in the default VRF and one in VRF SCALE128. Both
VRFs use `metric version 64bit`. The default VRF sets
`metric rib-scale 200` on both nodes, and VRF SCALE128 keeps the
default rib-scale of 128. In each VRF, nxos1 advertises a loopback and
redistributes a static route to Null0 with
`default-metric 10000 100 255 1 1500`.

| Node  | VRF      | Loopback      | Link        | Static route    |
| ----- | -------- | ------------- | ----------- | --------------- |
| nxos1 | default  | 10.255.0.1/32 | 10.0.0.0/31 | 192.0.2.0/24    |
| nxos1 | SCALE128 | 10.255.1.1/32 | 10.0.1.0/31 | 198.51.100.0/24 |
| nxos2 | default  | 10.255.0.2/32 | 10.0.0.1/31 |                 |
| nxos2 | SCALE128 | 10.255.1.2/32 | 10.0.1.1/31 |                 |

## Results

With 64-bit metrics, the RIB metric of an EIGRP route is its 64-bit
composite metric divided by the VRF's rib-scale, rounded down. Both VRFs
have the same 64-bit metrics, so only the divisor differs between them.
`show ip eigrp topology` on nxos2 prints the 64-bit metric with the RIB
metric in parentheses, for example `FD is 1392640(6963)`.

| Node  | VRF      | Prefix          | 64-bit metric | rib-scale | RIB metric |
| ----- | -------- | --------------- | ------------- | --------- | ---------- |
| nxos2 | default  | 10.255.0.1/32   | 1392640       | 200       | 6963       |
| nxos2 | default  | 192.0.2.0/24    | 131727360     | 200       | 658636     |
| nxos2 | SCALE128 | 10.255.1.1/32   | 1392640       | 128       | 10880      |
| nxos2 | SCALE128 | 198.51.100.0/24 | 131727360     | 128       | 1029120    |

`checks.yaml` checks these four routes on nxos2, with their next hops and
metrics. It also checks that nxos1 learns nxos2's two loopbacks.

NX-OS accepts `metric rib-scale` only once `metric version 64bit` is
configured. Under the default 32-bit metrics it prints `Configuration of
rib scale is not supported in 32bit metric version mode. Configuration
ignored.`, and the line does not appear in the running configuration.

The results above are from a boot. After `restart eigrp 1`, both nodes
kept `metric rib-scale 200` in the running configuration but reported
`Rib scale: 128` and computed the default VRF's RIB metrics with 128.
Removing and re-entering the line restored 200. Clearing neighbors,
flapping the links, and shutting down the EIGRP process did not change
the metrics.
