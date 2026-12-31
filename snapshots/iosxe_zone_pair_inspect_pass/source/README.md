# iosxe_zone_pair_inspect_pass

Replies to traffic that an IOS-XE zone-based firewall policy passes,
when the same policy also inspects other traffic.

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
`OUTSIDE`. Its only zone-pair is `INSIDE -> OUTSIDE`, and its policy
`PM-IN-OUT` has three classes, in this order:

1. `CM-BGP-LINK` (`match access-group name ACL-BGP-LINK`: TCP from
   10.0.1.1 to 10.0.2.2 port 179): `pass`.
2. `CM-TCP` (`match protocol tcp`): `inspect`.
3. `class-default`: `drop`.

There is no zone-pair `OUTSIDE -> INSIDE`.

The two BGP sessions:

| Session             | r1 side        | r2 side        | Class on fw          | Prefixes carried                 |
| ------------------- | -------------- | -------------- | -------------------- | -------------------------------- |
| link addresses      | 10.0.1.1 (Gi2) | 10.0.2.2 (Gi2) | `CM-BGP-LINK` (pass) | 192.168.1.0/24, 192.168.2.0/24   |
| Loopback0 addresses | 1.1.1.1        | 2.2.2.2        | `CM-TCP` (inspect)   | 192.168.11.0/24, 192.168.22.0/24 |

Each router sends a prefix over only one of the sessions (an outbound
prefix-list per neighbor), so the routes each router has tell which
session is up.

## What the device does

`inspect` is stateful and `pass` is not. A class's action decides what
happens to the replies, and it is the action of the class the forward
traffic matched, not whether the policy inspects anything at all:

- The session on the loopbacks comes up. `fw` inspects `r1`'s connection
  to `2.2.2.2:179` and lets `r2`'s replies back in. `r1` and `r2` each
  have the other's Loopback2 prefix (`192.168.22.0/24` on `r1`,
  `192.168.11.0/24` on `r2`) as a BGP route.
- The session on the link addresses stays down by design. `fw` forwards
  `r1`'s SYNs to `10.0.2.2:179` (the pass class) but keeps no session
  for them, and drops `r2`'s SYN-ACKs, since no zone-pair
  `OUTSIDE -> INSIDE` permits them. It also drops the SYNs `r2` sends to
  `10.0.1.1:179`. Neither router has the other's Loopback1 prefix.

The lab collects, beside the profile's commands, `fw`'s
`show zone-pair security`,
`show policy-map type inspect zone-pair sessions` (which lists only the
session on the loopbacks) and
`show platform hardware qfp active feature firewall drop all` (whose
`No Zone-pair found` counter counts the dropped SYN-ACKs and SYNs), and
`show ip bgp neighbors` of the link-address neighbor on `r1` and `r2`.

A model of the firewall that sets up a session for every flow the
zone-pair permits, once the policy inspects anything, lets `r2`'s
SYN-ACKs back in on the link-address session too. It then establishes
both sessions and predicts the Loopback1 routes over the link-address
session, which the device does not have. That is batfish/batfish#10760.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; GigabitEthernet1 is in no security zone.

`checks.yaml` requires both links of `fw` up, the static routes, the
session on the loopbacks Established on both routers with its routes,
and the session on the link addresses not Established on either router,
with neither of its routes. That session is down by design.
