# iosxe_eigrp_redistribute_ibgp

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records what IOS-XE does with a route learned over
iBGP when the router's EIGRP process redistributes BGP and its BGP
process has `bgp redistribute-internal`: the case of batfish/batfish#8848.

```text
        10.0.23.0/24                   10.0.34.0/24
  r2 ---------------------- r3 ---------------------- r4
  Gi2                   Gi2    Gi3                  Gi2
  iBGP AS 64512 <--------->    EIGRP AS 1 <--------->
  Loopback1 192.168.2.1/24
```

- r2 has 192.168.2.0/24 on Loopback1 and originates it into BGP with
  `redistribute connected`. Its only neighbor is r3, in its own AS.
- r3 runs iBGP to r2 and EIGRP 1 on both of its links (only r4 speaks
  EIGRP). Its EIGRP process has `redistribute bgp 64512` with
  `default-metric 10000 100 255 1 1500`, and its BGP process has
  `bgp redistribute-internal`.
- r4 runs only EIGRP 1.

IOS does not redistribute iBGP-learned routes into an IGP unless
`bgp redistribute-internal` is set. With it set, r3 installs
192.168.2.0/24 from iBGP (`B`, distance 200) and advertises it into
EIGRP 1. r4 installs it as an EIGRP external route (`D EX`, distance 170) via 10.0.34.3. r4 also learns 10.0.23.0/24 as an EIGRP internal
route (`D`), since r3 runs EIGRP on that link. The collected
`show ip route` of r3 and r4 show this.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that sets the hostname, creates the `admin` user, enables RESTCONF and
NETCONF, and puts GigabitEthernet1 in the `clab-mgmt` VRF. That VRF
appears in the collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires r3's two links up, the iBGP session up in both
directions, 192.168.2.0/24 on r3 and on r4, and 10.0.23.0/24 on r4. No
check type tests an EIGRP adjacency, so the EIGRP routes on r4 stand for
it. No session in the lab is meant to stay down.

## Batfish

Batfish treats `bgp redistribute-internal` on IOS as unsupported, and
its EIGRP redistribution policy for `redistribute bgp` matches eBGP
routes only. It therefore predicts that r3 does not put 192.168.2.0/24
into EIGRP and that r4 has no route to it, which the device contradicts
(batfish/batfish#8848). `validation/sickbay.yaml` records the failures
this causes.
