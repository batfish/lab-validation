# iosxe_eigrp_metric_weights

How Cisco IOS-XE (CSR1000v 17.03.08a, containerlab `cisco_csr1000v`)
computes the classic EIGRP composite metric when the K-values are not the
defaults (`metric weights`), for
[batfish/batfish#1946](https://github.com/batfish/batfish/issues/1946).

Two routers, joined by two links, run two classic-mode EIGRP processes.
Each process has its own link and its own loopback on each router.

```text
         Gi2  10.0.12.0/24  EIGRP AS 1 (metric weights 0 2 0 1 0 0)
   r1 ------------------------------------------------------------ r2
      ------------------------------------------------------------
         Gi3  10.0.21.0/24  EIGRP AS 2 (default K-values, the control)
```

| EIGRP AS | K-values                                     | r1 advertises           | r2 advertises           |
| -------- | -------------------------------------------- | ----------------------- | ----------------------- |
| 1        | `metric weights 0 2 0 1 0 0` on both routers | Loopback0 10.255.0.1/32 | Loopback0 10.255.0.2/32 |
| 2        | default (K1 = K3 = 1, others 0)              | Loopback1 10.255.1.1/32 | Loopback1 10.255.1.2/32 |

The weights in AS 1 are K1 = 2 and K3 = 1, with K2, K4 and K5 zero, so the
metric depends only on bandwidth and delay, which are fixed by the
interfaces, and not on load or reliability, which the device measures.
EIGRP neighbors form only when their K-values match, so both routers set
the same weights. `show ip protocols` reports
`Metric weight K1=2, K2=0, K3=1, K4=0, K5=0` for `eigrp 1`.

## What the device does

Each router installs the other's loopbacks:

| Router | Prefix        | AS  | Metric |
| ------ | ------------- | --- | ------ |
| r1     | 10.255.0.2/32 | 1   | 133376 |
| r2     | 10.255.0.1/32 | 1   | 133376 |
| r1     | 10.255.1.2/32 | 2   | 130816 |
| r2     | 10.255.1.1/32 | 2   | 130816 |

The path is one GigabitEthernet link (bandwidth 1000000 kb/s, delay 10 us)
to a loopback (delay 5000 us), so the scaled bandwidth is 10^7 / 10^6 = 10
and the total delay 501 tens of us. With the default K-values the metric
is 256 * (10 + 501) = 130816, as in AS 2. In AS 1 the device applies
K1 = 2: 256 * (2 * 10 + 501) = 133376.

## Sickbay

- r1, r2 `test_main_rib_routes`: batfish/batfish#1946. Batfish parses
  `metric weights` and reports it as not supported, then computes AS 1's
  loopback routes with the default K-values, 130816. The routes of AS 2
  match.

## Checks

There is no check type for an EIGRP adjacency, and `route_next_hops`
(which asserts a metric) is not implemented for IOS-XE. `checks.yaml`
requires the two links on r1 up and, on each router, the other's two
loopbacks, which stand for the two adjacencies. The metrics are in the
collected `show ip route`.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

The lab `nxos_eigrp_metric_weights` shows the same feature on NX-OS
(batfish/batfish#8314).
