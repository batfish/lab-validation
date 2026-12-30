# iosxe_eigrp_redistribute_no_metric

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records what IOS-XE does when connected and static
routes are redistributed into classic-mode EIGRP with no metric anywhere:
no `metric` on either `redistribute` line and no `default-metric` in the
process. IOS-XE redistributes the routes with the metric of the interface
each one uses. Batfish leaves them out. This is the behavior of
batfish/batfish#8203.

```text
  r1 Gi2 (.1) ------ 10.0.12.0/24, EIGRP AS 1 ------ Gi2 (.2) r2
```

r1 runs EIGRP AS 1 on GigabitEthernet2 only and has:

```text
interface Loopback0
 ip address 10.255.0.1 255.255.255.255
interface Loopback1
 ip address 10.1.1.1 255.255.255.0
ip route 192.0.2.0 255.255.255.0 Null0
ip route 198.51.100.0 255.255.255.0 10.1.1.2
router eigrp 1
 network 10.0.12.0 0.0.0.255
 redistribute connected
 redistribute static
```

The routes it redistributes are of three kinds:

| Prefix          | Kind on r1                                                                     |
| --------------- | ------------------------------------------------------------------------------ |
| 10.255.0.1/32   | connected (Loopback0), not in a `network`                                      |
| 10.1.1.0/24     | connected (Loopback1), not in a `network`                                      |
| 192.0.2.0/24    | static to an interface only (Null0)                                            |
| 198.51.100.0/24 | static to a next-hop address only (10.1.1.2, which resolves through Loopback1) |

r2 runs EIGRP AS 1 on GigabitEthernet2 and Loopback0 (10.255.0.2/32, an
internal route that shows the adjacency) and redistributes nothing.

## What the devices do

IOS-XE redistributes all four routes without a configured metric, taking
the metric from the interface the route uses. r2 installs them as EIGRP
external routes (`show/r2/show_ip_route.txt`):

```text
D EX     10.1.1.0/24 [170/130816] via 10.0.12.1, GigabitEthernet2
D EX     10.255.0.1/32 [170/130816] via 10.0.12.1, GigabitEthernet2
D EX  192.0.2.0/24 [170/2816] via 10.0.12.1, GigabitEthernet2
D EX  198.51.100.0/24 [170/130816] via 10.0.12.1, GigabitEthernet2
```

- Connected routes carry the metric of their interface. A loopback is
  8000000 Kbit with 5000 microseconds of delay; with r2's
  GigabitEthernet2 (1000000 Kbit, 10 microseconds) added, 130816.
- The static route to a next-hop address carries the metric of the
  interface the next hop resolves through (Loopback1): 130816.
- The static route to Null0 carries a metric of 256 on r1 (no delay, no
  bandwidth limit), so r2 installs only its own link's metric, 2816.

On r1, `show ip eigrp topology` lists these as `via Rconnected
(128256/0)` and `via Rstatic (256/0)` / `via Rstatic (128256/0)`.

The result was the same on every deploy and after clearing the EIGRP
adjacency, flapping either router's link, and removing and re-adding the
`redistribute` lines in either order. With the two `redistribute` lines
removed, r2 has none of the four routes.

## What Batfish does

batfish/batfish#8203: Batfish redistributes non-EIGRP routes into EIGRP
only when the `redistribute` line or `default-metric` gives a metric.
Without one it reports `Unable to redistribute ... into EIGRP proc 1 - no
metric` and leaves the redistribution out, so r2 has none of the four
external routes. `test_main_rib_routes` on r2 fails; see
`validation/sickbay.yaml`.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

There is no check type for an EIGRP adjacency. `checks.yaml` checks that
the link is up on both routers, that r1 has r2's Loopback0 (learned over
the adjacency), and that r2 has each of the four redistributed routes.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_eigrp_redistribute_no_metric --collected-dir collected --snapshots-dir snapshots
```
