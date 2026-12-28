# iosxe_ibgp_redistribute_eigrp

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records what IOS-XE does with a route learned over
iBGP when BGP is redistributed into EIGRP and `bgp
redistribute-internal` is configured, the behavior of
batfish/batfish#8848.

```text
                10.0.23.0/24                 10.0.34.0/24
  dev2 -------------------- dev3 ---------------------- dev4
  Loopback1   Gi2        Gi2    Gi3                  Gi2
  192.168.2.0/24
  <----- iBGP AS 64512 ----->  <------- EIGRP AS 1 ------->
```

- dev2 runs only iBGP AS 64512 to dev3 and originates its connected
  Loopback1 (192.168.2.0/24) in BGP with `network 192.168.2.0 mask
255.255.255.0`.
- dev3 runs iBGP to dev2 with `bgp redistribute-internal`, and EIGRP 1
  on GigabitEthernet3 toward dev4. EIGRP 1 redistributes BGP:

  ```text
  ip access-list extended ALL_PERMIT
   permit ip any any
  route-map ALL_PERMIT_MAP permit 10
   match ip address ALL_PERMIT
  router eigrp 1
   default-metric 10000 100 255 1 1500
   network 10.0.34.0 0.0.0.255
   redistribute bgp 64512 route-map ALL_PERMIT_MAP
  router bgp 64512
   bgp redistribute-internal
   neighbor 10.0.23.2 remote-as 64512
  ```

- dev4 runs only EIGRP 1 toward dev3.

## What the device does

dev3 installs 192.168.2.0/24 as an iBGP route (`B ... [200/0] via
10.0.23.2`). Because of `bgp redistribute-internal`, `redistribute bgp
64512` puts that iBGP route into EIGRP 1, and dev3 advertises it to
dev4 as an external EIGRP route. dev4 installs it as
`D EX 192.168.2.0/24 [170/281856] via 10.0.34.3`: the metric is the one
computed from dev3's `default-metric` plus dev4's link, and EIGRP's
external topology entry names BGP AS 64512 as the source protocol.

dev4's route survives `clear ip bgp *` and `clear ip eigrp neighbors`
and flaps of either link, and is the same after a fresh deploy.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires dev3's two links up, the iBGP session up on both
ends, 192.168.2.0/24 on dev3 (learned over iBGP), and 192.168.2.0/24 on
dev4. There is no check type for an EIGRP adjacency, so dev4's route
stands for it. Every session in the lab is expected up.

## Batfish

When this lab was collected, Batfish predicted no route for
192.168.2.0/24 on dev4: it redistributes only eBGP routes into EIGRP
for `redistribute bgp`, and does not model `bgp redistribute-internal`.
`validation/sickbay.yaml` marks dev4's main RIB test as an expected
failure for batfish/batfish#8848. Every other main RIB and BGP RIB test
passes.
