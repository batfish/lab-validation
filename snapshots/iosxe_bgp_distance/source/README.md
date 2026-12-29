# iosxe_bgp_distance

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a), for batfish/batfish#6331: `distance bgp <external> <internal>
<local>` under `router bgp` sets the administrative distances of the
router's eBGP, iBGP and locally generated BGP routes.

```text
  r2 (AS 65002) Gi2 (.2) --- 10.12.0.0/30, eBGP --- Gi2 (.1) r1 (AS 65001)
  r3 (AS 65001) Gi2 (.2) --- 10.13.0.0/30, iBGP --- Gi3 (.1) r1
```

r1 is the device under test. Its `address-family ipv4` under
`router bgp 65001` has `distance bgp 30 255 220`, the form of the command
in the issue, whose configs have an iBGP distance of 255 too.

| Prefix          | r1 learns it from                                   |
| --------------- | --------------------------------------------------- |
| 192.0.2.0/24    | r2, over eBGP only                                  |
| 198.51.100.0/24 | r2, over eBGP, and a floating static at distance 25 |
| 203.0.113.0/24  | r3, over iBGP only                                  |
| 10.1.0.0/16     | its own `aggregate-address` (component 10.1.0.1/32) |

The floating static has a next hop address (10.12.0.2) and not Null0:
IOS prints no `[distance/metric]` for a static route to an interface, so
the route's distance would not be in `show ip route`.

## What the device does

r1's `show ip route` (`show/r1/show_ip_route.txt`) and `show ip bgp`
(`show/r1/show_ip_bgp_all.txt`):

- `B 192.0.2.0/24 [30/0] via 10.12.0.2`: the eBGP route has distance 30.
- `S 198.51.100.0/24 [25/0] via 10.12.0.2`: the static at 25 is installed
  over the eBGP route at 30. In the BGP table the eBGP path is `r>`
  (RIB-failure).
- 203.0.113.0/24 is not in the RIB. In the BGP table it is the best path
  (`*>i`), but a route with distance 255 is never installed.
- `B 10.1.0.0/16 [220/0] ... Null0`: the aggregate has distance 220.

The same routes and distances were seen on every bring-up of the lab, and
after clearing the BGP sessions, after bringing the iBGP session up before
the eBGP one, and after removing and re-adding the static.

## What Batfish does

batfish/batfish#6331: Batfish parses `distance bgp` and ignores it without
a warning, so it uses IOS's default distances: eBGP 20, iBGP 200, local 200. r1's RIB in Batfish has 192.0.2.0/24 at 20, the eBGP route for
198.51.100.0/24 at 20 instead of the static, 203.0.113.0/24 at 200, and the
aggregate at 200. `test_main_rib_routes` on r1 fails on those routes; see
`validation/sickbay.yaml`. The BGP tables (`test_bgp_rib_routes`) agree: IOS
shows no distance in them.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config that
creates the `admin` user and puts GigabitEthernet1 in the `clab-mgmt` VRF;
that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

`checks.yaml` checks that both of r1's links and sessions are up, that r1
has the eBGP route 192.0.2.0/24 and its aggregate, and that r2 and r3 have
the aggregate, which shows that each session carries routes. No check asks
for 203.0.113.0/24 in r1's RIB: r1 does not install it.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_bgp_distance --collected-dir collected --snapshots-dir snapshots
```
