# iosxe_bgp_med_rr_oscillation

Five Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) in AS 65000 and two FRR routers as their eBGP neighbors. The lab
records which path IOS-XE selects when MED, compared only between paths from
the same neighbor AS, makes best-path preference cyclic: the route-reflector
topology of RFC 3345, type I, without `bgp deterministic-med`. It is for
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
toward their reflector.

e2 (AS 2) and e3 (AS 3) originate 192.0.2.0/24 from a blackhole static
route. c1, c2 and c3 set the MED on it with an inbound route-map, so the
three paths into AS 65000 are:

- r1: e2 to c1, AS path `2`, MED 1
- r2: e2 to c2, AS path `2`, MED 10
- r3: e3 to c3, AS path `3`, MED 5

At b the IGP metric to the next hop is 3 for r2 (c2), 4 for r3 (c3) and 12
for r1 (c1). By the usual best-path rules r2 beats r3 and r3 beats r1 on IGP
metric, and r1 beats r2 on MED (same neighbor AS 2), so no path beats both
others. When b reflects r1 to c2, c2 prefers it over its own eBGP r2,
because MED is compared before eBGP over iBGP, and stops advertising r2.

### Arrival order

Which path b selects depends on the order in which the paths reach it. With
e2's `advertise-map` removed and the three eBGP sessions brought up one at a
time, in all six orders and twice each, b was stable every time and selected
the path it had held longest:

| Sessions brought up | Paths at b | b's best |
| ------------------- | ---------- | -------- |
| r1, r2, r3          | r1, r3     | r1       |
| r1, r3, r2          | r1, r3     | r1       |
| r2, r1, r3          | r1, r3     | r1       |
| r2, r3, r1          | r1, r2, r3 | r2       |
| r3, r1, r2          | r1, r2, r3 | r3       |
| r3, r2, r1          | r1, r2, r3 | r3       |

With only r1 and r3 at b and r1 received first, b keeps r1 although r3 has
the lower IGP metric. No order oscillated. With `bgp deterministic-med` on a
and b, b selected r3 in all six orders.

The lab fixes the order so that r3 is always oldest at b:

- e3 also originates a marker, 198.18.0.0/24, and sends it with r3.
- e2 advertises its prefixes only once the marker has come back to it
  through AS 65000 (`advertise-map HELD exist-map MARKER`, rechecked every
  5 seconds). The marker reaches e2 only after b has received c3's update,
  so r1 and r2 reach b after r3.
- e2 also sends 198.51.100.0/24 and 203.0.113.0/24; c1 lets in only the
  first and c2 only the second. `checks.yaml` waits for both at b, which
  shows that b has received r1 (reflected by a) and r2.

FRR applies neither the outbound route-map's `set` clauses nor its filters
to the prefixes of a conditional advertisement, which is why the MEDs and
the control-prefix filters are on the IOS-XE side.

## What the device does

b has all three paths, r1 and r2 received after r3, and selects r3 with
next hop 10.255.0.13 (`show/b/show_ip_bgp_all.txt`, `show/b/show_ip_route.txt`).
Because b's best is r3, c2 receives r3 from b, keeps its eBGP r2 and keeps
advertising it, so b's paths do not change again and the selection is stable.
a selects r1 and has r3 from b as its other path. b also selected r3 after
hard and soft clears, a flap of each eBGP session, and a flap of the b-c3
link. In an order where r1 or r2 reaches b first, b selects that path instead.

## Startup configs

`configs/<node>.cfg` are IOS CLI and `configs/e2.conf`, `configs/e3.conf` are
FRR. vrnetlab prepends a bootstrap config that creates the `admin` user and
puts GigabitEthernet1 in the `clab-mgmt` VRF, which appears in the collected
`show vrf` and `show ip route vrf clab-mgmt`.

`checks.yaml` requires every BGP session Established, the loopbacks in
OSPF, a route to 192.0.2.0/24 on each router in AS 65000, and at b the
marker and both control prefixes. It does not name the path b selects:
that is what the lab records.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_bgp_med_rr_oscillation --collected-dir collected --snapshots-dir snapshots
```
