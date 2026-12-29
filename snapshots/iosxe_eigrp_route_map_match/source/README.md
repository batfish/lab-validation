# iosxe_eigrp_route_map_match

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a). The lab records which EIGRP routes IOS-XE lets through an
inbound EIGRP route-map (`distribute-list route-map EIGRP_IN in`) that
uses `match metric`, `match metric external`, and
`match source-protocol` (batfish/batfish#2070).

The conditions under test:

- `match metric <value> +- <deviation>`: the route's composite metric;
- `match metric external <value>`: the external protocol metric an EIGRP
  external route carries (for a route redistributed from BGP, its MED);
- `match source-protocol bgp <asn>` and `match source-protocol static`:
  the external protocol and AS number an EIGRP external route carries.

```text
        10.0.1.0/31                  10.0.12.0/24
  dev0 -------------- dev1 ---------------------- dev2
     Gi2          Gi2    Gi3                  Gi2
  <-- eBGP 65000/45000 -->  <-------- EIGRP AS 100 -------->
```

- dev0 (BGP AS 65000) originates 10.50.1.0/24, 10.50.2.0/24,
  10.51.1.0/24 and 10.51.2.0/24 from Null0 statics, and sends
  10.50.1.0/24 with MED 500 and 10.50.2.0/24 with MED 900.
- dev1 (BGP AS 45000, EIGRP AS 100) runs EIGRP on its link to dev2 and on
  Loopback0 (10.99.1.1/32) and Loopback1 (10.99.1.2/32, `delay 1000`). It
  redistributes BGP and two Null0 statics (10.61.1.0/24, 10.61.2.0/24)
  into EIGRP 100, with `metric 100000 100 255 1 1500`.
- dev2 (EIGRP AS 100) filters what it learns with `EIGRP_IN`. Each deny
  clause pairs a prefix-list of two routes with one of the conditions
  under test, so that one route of the pair matches and the other does
  not. Clause 100 permits everything else.

| Clause | Prefix-list pair                          | Condition                         |
| ------ | ----------------------------------------- | --------------------------------- |
| 10     | 10.99.1.1/32, 10.99.1.2/32                | `match metric 258000 +- 2000`     |
| 20     | 10.50.1.0/24, 10.50.2.0/24                | `match metric external 500`       |
| 30     | 10.51.1.0/24 (BGP), 10.61.1.0/24 (static) | `match source-protocol bgp 45000` |
| 40     | 10.51.2.0/24 (BGP), 10.61.2.0/24 (static) | `match source-protocol static`    |

## What the lab shows

On dev2, IOS-XE denies exactly one route of each pair and installs the
other:

- 10.99.1.2/32 (composite metric 258816, within 258000 +- 2000) is denied;
  10.99.1.1/32 (130816) is installed as `D`.
- 10.50.1.0/24 (external metric 500, from the MED) is denied;
  10.50.2.0/24 (external metric 900) is installed as `D EX`.
- 10.51.1.0/24 (external protocol BGP, AS 45000: the AS of dev1's BGP
  process, not the route's origin AS 65000) is denied; the static
  10.61.1.0/24 is installed.
- 10.61.2.0/24 (external protocol Static) is denied; the BGP
  10.51.2.0/24 is installed.

So the match is on the EIGRP route's own fields: its composite metric
and the external data (protocol, AS number, external metric) that dev1
put in the external route, not on the protocol (EIGRP) that dev2 learned
it from.

IOS-XE 17.03.08a accepts `match metric external 500 +- 100` but keeps
only `match metric external 500` in its running config, so the config
here says that. The internal `match metric 258000 +- 2000` keeps its
deviation.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires dev1's two links up, its BGP session to dev0
established, the four BGP routes on dev1, and on dev2 the route of each
pair that `EIGRP_IN` permits (dev1's Loopback0 there stands for the
EIGRP adjacency, for which there is no check type). The denied routes
have no check.

## Batfish

batfish/batfish#2070: Batfish does not model these match conditions for
EIGRP routes. It does not parse `match metric` (internal or external) and
drops `match source-protocol bgp 45000` with a "not currently supported"
warning, so clauses 10, 20 and 30 match on their prefix-list alone and
deny both routes of their pair. It reads `match source-protocol static`
as a match on the protocol of the route being evaluated, which on dev2 is
EIGRP external, so clause 40 denies neither route. Batfish's dev2 holds
only 10.51.2.0/24 and 10.61.2.0/24 of the eight; `test_main_rib_routes`
on dev2 is an expected failure in `validation/sickbay.yaml`.
