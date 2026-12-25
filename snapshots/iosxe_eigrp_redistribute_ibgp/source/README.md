# iosxe_eigrp_redistribute_ibgp

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records what IOS-XE does with EIGRP routes that are
redistributed into iBGP, the behavior of batfish/batfish#8847.

```text
        10.0.23.0/24                 10.0.34.0/24
  dev2 -------------- dev3 ---------------------- dev4
     Gi2          Gi2    Gi3                  Gi2   Loopback0 10.0.45.4/24
  <--- iBGP AS 64512 --->  <-------- EIGRP AS 1 -------->
```

- dev4 runs EIGRP 1 on GigabitEthernet2 and on Loopback0
  (10.0.45.0/24).
- dev3 runs EIGRP 1 on both of its links (its `network` statements
  cover 10.0.23.0/24 and 10.0.34.0/24) and iBGP AS 64512 to dev2. It
  redistributes EIGRP 1 into BGP:

  ```text
  ip access-list extended EIGRP_LIST
   10 permit ip any any
  route-map EIGRP_MAP permit 10
   match ip address EIGRP_LIST
  router bgp 64512
   bgp redistribute-internal
   neighbor 10.0.23.2 remote-as 64512
   redistribute eigrp 1 route-map EIGRP_MAP
  ```

- dev2 runs only iBGP to dev3.

## What the device does

`redistribute eigrp 1` on dev3 puts into BGP both the EIGRP-learned
route and the connected routes of the interfaces EIGRP 1 runs on. In
dev3's `show ip bgp all`, all three are locally originated with origin
incomplete:

- 10.0.45.0/24, learned by EIGRP from dev4. Its BGP next hop is the
  EIGRP next hop, 10.0.34.4, and its MED is the EIGRP metric, 130816.
- 10.0.34.0/24 and 10.0.23.0/24, connected and covered by EIGRP 1.
  Their next hop is 0.0.0.0 and their MED 0.

dev3 advertises them to dev2 over iBGP and leaves the next hop
unchanged. dev2 installs 10.0.45.0/24 via 10.0.34.4, resolved
recursively over the iBGP route 10.0.34.0/24 via 10.0.23.3, and installs
10.0.34.0/24 via 10.0.23.3. Its own connected 10.0.23.0/24 wins over the
iBGP copy, which `show ip bgp all` marks `r` (RIB-failure).

`bgp redistribute-internal` is in dev3's config because it is in the
configuration reported in batfish/batfish#8847. It affects only the
redistribution of iBGP routes into an IGP, which this lab does not
configure.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires dev3's two links up, the iBGP session up on
both ends, 10.0.45.0/24 on dev3 (there is no check type for an EIGRP
adjacency, so this route stands for it), and 10.0.45.0/24 and
10.0.34.0/24 on dev2. IOS-XE holds back BGP's first best-path run for
about a minute after boot, so the dev2 checks pass a little after the
session comes up.

## Batfish

When this lab was collected, Batfish predicted the same main and BGP
RIBs as the device on every node, so the lab has no sickbay
entry.
