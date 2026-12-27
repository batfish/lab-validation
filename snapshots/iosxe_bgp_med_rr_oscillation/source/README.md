# iosxe_bgp_med_rr_oscillation

Five Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) in AS 65000 and two FRR routers as their eBGP neighbors. The lab
records which path IOS-XE selects, with `bgp deterministic-med` on both
route reflectors, in the route-reflector topology of RFC 3345, type I, where
MED compared pairwise makes best-path preference cyclic. Batfish does not
model deterministic MED (batfish/batfish#10535). The lab was built for
batfish/batfish#10544.

```text
            e2 (AS 2)                     e3 (AS 3)
        MED 1 /    \ MED 10                  | MED 5
             c1      c2 ------ b ------ c3 --+
              \   cost 2 /    \ cost 3
       cost 1  a --------------+
                  cost 10
```

| Link             | Subnet      | Use                  |
| ---------------- | ----------- | -------------------- |
| a Gi2 - c1 Gi2   | 10.0.1.0/30 | OSPF area 0, cost 1  |
| a Gi3 - b Gi2    | 10.0.2.0/30 | OSPF area 0, cost 10 |
| b Gi3 - c2 Gi2   | 10.0.3.0/30 | OSPF area 0, cost 2  |
| b Gi4 - c3 Gi2   | 10.0.4.0/30 | OSPF area 0, cost 3  |
| c1 Gi3 - e2 eth1 | 10.1.1.0/30 | eBGP                 |
| c2 Gi3 - e2 eth2 | 10.1.2.0/30 | eBGP                 |
| c3 Gi3 - e3 eth1 | 10.1.3.0/30 | eBGP                 |

Loopback0 is 10.255.0.1 on a, 10.255.0.2 on b, and 10.255.0.11/.12/.13 on
c1/c2/c3, all in OSPF. a is a route reflector with client c1; b is a route
reflector with clients c2 and c3; a and b are non-client iBGP peers. All
iBGP sessions run between loopbacks, and the clients set next-hop-self
toward their reflector. a and b run `bgp deterministic-med`.

e2 (AS 2) and e3 (AS 3) originate 192.0.2.0/24 from a blackhole static
route. c1, c2 and c3 set the MED on it with an inbound route-map, so the
three paths into AS 65000 are:

- r1: e2 to c1, AS path `2`, MED 1
- r2: e2 to c2, AS path `2`, MED 10
- r3: e3 to c3, AS path `3`, MED 5

At b the IGP metric to the next hop is 3 for r2 (c2), 4 for r3 (c3) and 12
for r1 (c1). Compared pairwise, r2 beats r3 and r3 beats r1 on IGP metric,
and r1 beats r2 on MED (same neighbor AS 2), so no path beats both others.
Without deterministic MED, which path IOS-XE selects then depends on the
order in which the paths arrive.

With `bgp deterministic-med`, IOS-XE first picks the best path within each
neighbor AS, using the MED: r1 over r2 in AS 2. It then compares that winner
with r3 without the MED, and r3 wins on IGP metric (4 vs 12).

## What the device does

b holds all three paths and selects r3, next hop 10.255.0.13
(`show/b/show_ip_bgp_all.txt`, `show/b/show_ip_route.txt`). Because b's best
is r3, c2 receives r3 from b, keeps its own eBGP r2 and advertises it to b; a
selects r1. Over 5 deploys from scratch, the six orders of bringing
up the three eBGP sessions one at a time, soft and hard clears of the BGP
sessions, a flap of each eBGP session and a flap of the b - c3 link, b held
all three paths and selected r3 every time, and the selection then stayed
unchanged for at least two minutes.

e2 also sends two control prefixes, 198.51.100.0/24 and 203.0.113.0/24; c1
lets in only the first and c2 only the second. FRR applies its eBGP policy
`ALLOW`, which permits everything, in both directions, since FRR requires a
policy on eBGP sessions.

## Startup configs

`configs/<node>.cfg` are IOS CLI and `configs/e2.conf`, `configs/e3.conf` are
FRR. vrnetlab prepends a bootstrap config that creates the `admin` user and
puts GigabitEthernet1 in the `clab-mgmt` VRF, which appears in the collected
`show vrf` and `show ip route vrf clab-mgmt`.

`checks.yaml` requires every BGP session Established, the loopbacks in
OSPF, a route to 192.0.2.0/24 on each router in AS 65000, and both control
prefixes at b and at e3. It does not name the path b selects: that is what
the lab records.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_bgp_med_rr_oscillation --collected-dir collected --snapshots-dir snapshots
```
