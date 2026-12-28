# iosxe_eigrp_redistribute_eigrp

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records what IOS-XE does when a router redistributes
two classic-mode EIGRP processes into each other with a plain
`redistribute eigrp <asn>`, the behavior of batfish/batfish#8567.

```text
        10.0.12.0/24                 10.0.23.0/24
  dev1 -------------- dev2 ---------------------- dev3
     Gi2          Gi2    Gi3                  Gi2
  Lo0 10.99.1.1/32   Lo100 10.99.100.2/32        Lo0 10.99.3.3/32
                     Lo200 10.99.200.2/32
  <--- EIGRP AS 100 --->  <-------- EIGRP AS 200 -------->
```

- dev1 runs EIGRP 100 on GigabitEthernet2 and Loopback0.
- dev3 runs EIGRP 200 on GigabitEthernet2 and Loopback0.
- dev2 runs EIGRP 100 on GigabitEthernet2 and Loopback100, and EIGRP 200
  on GigabitEthernet3 and Loopback200. It redistributes each process into
  the other, with no metric and no route-map:

  ```text
  router eigrp 100
   network 10.0.12.0 0.0.0.255
   network 10.99.100.2 0.0.0.0
   redistribute eigrp 200
  router eigrp 200
   network 10.0.23.0 0.0.0.255
   network 10.99.200.2 0.0.0.0
   redistribute eigrp 100
  ```

## What the lab shows

`redistribute eigrp 200` puts into EIGRP 100 both the routes EIGRP 200
learned (dev3's 10.99.3.3/32) and the connected networks of the
interfaces EIGRP 200 runs on (10.0.23.0/24 and 10.99.200.2/32). dev1
installs all three as `D EX`, administrative distance 170. The other
direction is the same: dev3 installs 10.99.1.1/32, 10.0.12.0/24 and
10.99.100.2/32 as `D EX`. No `metric` or `default-metric` is configured:
between EIGRP processes the metric is carried over.

batfish/batfish#8567 reports that Batfish redistributed only the
EIGRP-learned routes and left out the connected ones.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires dev2's two links up, dev1's and dev3's loopbacks
on dev2 (there is no check type for an EIGRP adjacency, so these routes
stand for the two adjacencies), and on each of dev1 and dev3 the three
routes redistributed from the other process.

## Batfish

When this lab was collected, Batfish's data plane failed on it with
`EIGRP route: missing eigrp-metric`. Batfish matches the connected
routes of the source process for redistribution, but with no `metric`
or `default-metric` configured it has no EIGRP metric to give them. The
device uses the metric the route has in the source process. Every test
that needs the data plane fails on every node, and
`validation/sickbay.yaml` marks them as expected failures citing
batfish/batfish#10705. Once the data plane computes,
`test_main_rib_routes` on dev1 and dev3 is the test that shows whether the
redistributed connected routes are there, with the device's metrics.

The lab `iosxe_eigrp_multi_process` covers redistribution between EIGRP
processes with an explicit `redistribute eigrp <asn> metric ...`, which
Batfish models.
