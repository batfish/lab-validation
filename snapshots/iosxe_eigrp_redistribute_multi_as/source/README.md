# iosxe_eigrp_redistribute_multi_as

Four Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records what IOS-XE does when one EIGRP process
redistributes two other EIGRP processes. This is the behavior of
batfish/batfish#8568.

```text
                                 +--Gi3-- 10.0.35.0/24 --Gi2-- dev5   Loopback20 10.99.20.5/32
                                 |        EIGRP AS 20
  dev1 --Gi2-- 10.0.13.0/24 --Gi2-- dev3
  Loopback10 10.99.10.1/32       |
       EIGRP AS 10               +--Gi4-- 10.0.37.0/24 --Gi2-- dev7   Loopback30 10.99.30.7/32
                                          EIGRP AS 30
```

- dev1 runs EIGRP 10 on its link to dev3 and on Loopback10.
- dev5 runs EIGRP 20 on its link to dev3 and on Loopback20.
- dev7 runs EIGRP 30 on its link to dev3 and on Loopback30.
- dev3 runs all three processes, one on each link. Its EIGRP 10
  redistributes both of the other processes, AS 20 first:

  ```text
  router eigrp 10
   network 10.0.13.0 0.0.0.255
   redistribute eigrp 20 metric 1000000 10 255 1 1500
   redistribute eigrp 30 metric 1000000 10 255 1 1500
  ```

  Nothing is redistributed back into AS 20 or AS 30.

The configuration in batfish/batfish#8568 gives no `metric` on the
`redistribute eigrp` statements. On the device that works the same way:
the redistributed routes keep their EIGRP metric, and the connected
routes get one too. Batfish, however, fails to compute its data plane
for that configuration (batfish/batfish#10705). That happens with a
single `redistribute eigrp` as well as with two. The explicit metric
keeps that failure out of this lab, so that the lab's route tests show
what happens to the two redistributions.

## What the device does

Both `redistribute eigrp` statements take effect. dev1's `show ip
route` holds, as `D EX` routes via dev3 (10.0.13.3):

- from AS 20: dev5's 10.99.20.5/32 and dev3's EIGRP 20 link
  10.0.35.0/24, which is connected on dev3
- from AS 30: dev7's 10.99.30.7/32 and dev3's EIGRP 30 link
  10.0.37.0/24, which is connected on dev3

All four carry the same metric, 5376: the metric given on the
`redistribute` statements plus dev1's link to dev3. `redistribute
eigrp <AS>` puts both the routes that process learned and the connected
routes of the interfaces it runs on into EIGRP 10. dev5 and dev7 learn
nothing from dev3, since nothing is redistributed into AS 20 or AS 30.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires dev3's three links up. There is no check type
for an EIGRP adjacency, so for each of dev3's adjacencies the check is
that dev3 holds the neighbor's loopback. The checks also require the
four routes above on dev1. Every EIGRP adjacency in the lab is meant to
come up.

## Batfish

When this lab was collected, Batfish predicted the same main RIB as
the device on every node, with both AS 20 and AS 30 routes on dev1, so
the lab has no sickbay entry.
