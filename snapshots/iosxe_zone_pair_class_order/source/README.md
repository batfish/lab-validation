# iosxe_zone_pair_class_order

The order in which an IOS-XE zone-based firewall's `policy-map type
inspect` tries its classes, when a flow matches more than one class.

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) in a line. `fw` runs a zone-based firewall and no routing
protocol. `r1` and `r2` configure two eBGP multihop sessions with each
other through it, with static routes to each other's link and Loopback0.

```text
         10.0.1.0/24                     10.0.2.0/24
  r1 Gi2 ----------- Gi2 fw Gi3 ----------- Gi2 r2
  AS 65001          INSIDE  OUTSIDE              AS 65002
  Loopback0 1.1.1.1/32                  Loopback0 2.2.2.2/32
  Loopback1 192.168.1.1/24              Loopback1 192.168.2.1/24
  Loopback2 192.168.11.1/24             Loopback2 192.168.22.1/24
```

`fw` puts GigabitEthernet2 in zone `INSIDE` and GigabitEthernet3 in zone
`OUTSIDE`. Its only zone-pair is `INSIDE -> OUTSIDE`. Its policy
`PM-IN-OUT` has these classes, configured in this order, which is the
reverse of the order of their names:

1. `Z-LINK-BGP` (TCP from 10.0.1.1 to 10.0.2.2 port 179): `drop`.
2. `Y-LOOP-BGP` (TCP from 1.1.1.1 to 2.2.2.2 port 179): `inspect`.
3. `B-LINK-TCP` (TCP from 10.0.1.0/24 to any): `inspect`.
4. `A-LOOP-TCP` (TCP from 1.1.1.1 to any): `drop`.
5. `class-default`: `drop`.

There is no zone-pair `OUTSIDE -> INSIDE`.

The two BGP sessions, and the classes that the connection `r1` opens for
each of them matches:

| Session             | r1 side        | r2 side        | Classes it matches, configured order    | Prefixes carried                 |
| ------------------- | -------------- | -------------- | --------------------------------------- | -------------------------------- |
| link addresses      | 10.0.1.1 (Gi2) | 10.0.2.2 (Gi2) | `Z-LINK-BGP` drop, `B-LINK-TCP` inspect | 192.168.1.0/24, 192.168.2.0/24   |
| Loopback0 addresses | 1.1.1.1        | 2.2.2.2        | `Y-LOOP-BGP` inspect, `A-LOOP-TCP` drop | 192.168.11.0/24, 192.168.22.0/24 |

Each router sends a prefix over only one of the sessions (an outbound
prefix-list per neighbor), so the routes each router has tell which
session is up.

## What the device does

IOS-XE applies the first class that matches, in the order the classes
are configured, whatever their names:

- The session on the loopbacks comes up. Its connection matches
  `Y-LOOP-BGP` before `A-LOOP-TCP`; `fw` inspects it and lets `r2`'s
  replies back in. `r1` and `r2` each have the other's Loopback2 prefix
  (`192.168.22.0/24` on `r1`, `192.168.11.0/24` on `r2`) as a BGP route.
- The session on the link addresses stays down by design. Its connection
  matches `Z-LINK-BGP` before `B-LINK-TCP`, and `fw` drops `r1`'s SYNs. It
  also drops the SYNs `r2` sends to `10.0.1.1:179`, since no zone-pair
  `OUTSIDE -> INSIDE` permits them. Neither router has the other's
  Loopback1 prefix.

The lab collects, beside the profile's commands, `fw`'s
`show zone-pair security`,
`show policy-map type inspect zone-pair ZP-IN-OUT` (the packets each
class has matched),
`show policy-map type inspect zone-pair sessions` (which lists only the
session on the loopbacks) and
`show platform hardware qfp active feature firewall drop all`, and
`show ip bgp neighbors` of the link-address neighbor on `r1` and `r2`.

A model that tries the classes in the order of their names instead
(`A-LOOP-TCP`, `B-LINK-TCP`, `Y-LOOP-BGP`, `Z-LINK-BGP`) drops the
session on the loopbacks and inspects the one on the link addresses, so it
predicts the opposite of each: the Loopback1 routes and not the Loopback2
routes. That is batfish/batfish#10879.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; GigabitEthernet1 is in no security zone.

`checks.yaml` requires both links of `fw` up, the static routes, the
session on the loopbacks Established on both routers with its routes,
and the session on the link addresses not Established on either router,
with neither of its routes. That session is down by design.
