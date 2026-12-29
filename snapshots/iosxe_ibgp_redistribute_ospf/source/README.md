# iosxe_ibgp_redistribute_ospf

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records what IOS-XE does with a route learned over
iBGP when BGP is redistributed into OSPF and `bgp
redistribute-internal` is configured, the behavior of
batfish/batfish#3230. `iosxe_ibgp_redistribute_eigrp` shows the same
command with EIGRP as the IGP.

```text
                10.0.23.0/24                 10.0.34.0/24
  dev2 -------------------- dev3 ---------------------- dev4
  Loopback1   Gi2        Gi2    Gi3                  Gi2
  192.168.2.0/24
  <----- iBGP AS 64512 ----->  <------ OSPF 1 area 0 ------>
```

- dev2 runs only iBGP AS 64512 to dev3 and originates its connected
  Loopback1 (192.168.2.0/24) in BGP with `network 192.168.2.0 mask
255.255.255.0`.
- dev3 runs iBGP to dev2 with `bgp redistribute-internal`, and OSPF 1
  area 0 on GigabitEthernet3 toward dev4. OSPF 1 redistributes BGP with
  no metric, metric type or route-map:

  ```text
  router ospf 1
   network 10.0.34.0 0.0.0.255 area 0
   redistribute bgp 64512 subnets
  router bgp 64512
   bgp redistribute-internal
   neighbor 10.0.23.2 remote-as 64512
  ```

  IOS-XE 17.3 stores `redistribute bgp 64512 subnets` as `redistribute
bgp 64512`: classless redistribution is its default, and the collected
  running config shows the shorter form.

- dev4 runs only OSPF 1 toward dev3.
- The dev3-dev4 link is `ip ospf network point-to-point` on both ends,
  so the adjacency forms without a DR election.

## What the device does

dev3 installs 192.168.2.0/24 as an iBGP route (`B ... [200/0] via
10.0.23.2`; `show ip route 192.168.2.0` says `Advertised by ospf 1
subnets`). Because of `bgp redistribute-internal`, `redistribute bgp
64512` puts that iBGP route into OSPF 1: dev3 originates a type-5 LSA
for it with metric type 2, metric 1 and tag 0 (the defaults for BGP
redistributed into OSPF), and dev4 installs
`O E2 192.168.2.0/24 [110/1] via 10.0.34.3`.

The route is the same after a fresh deploy, after `clear ip bgp *` and
`clear ip ospf process` on dev3, after flaps of either of dev3's links,
and whether the OSPF adjacency or the iBGP session comes up first. With
`no bgp redistribute-internal` on dev3, dev4 has no route to
192.168.2.0/24.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires dev3's two links up, the iBGP session up on both
ends, 192.168.2.0/24 on dev3 (learned over iBGP), and 192.168.2.0/24 on
dev4. There is no check type for an OSPF adjacency, so dev4's route
stands for it. Every session in the lab is expected up.

## Batfish

When this lab was collected, Batfish predicted the same main and BGP
RIBs as the device on every node, including dev4's
`O E2 192.168.2.0/24` with metric 1, so the lab has no sickbay entry.
