# iosxr_class_map_match_not

Tests what IOS XR does with a negated match in a class-map,
`match not dscp ipv4 cs2`, used by an input QoS policy that drops what
the class matches. batfish/batfish#1835 reports that Batfish does not
implement `match not` in IOS XR class-maps (its parser files the line
as unsupported). Batfish does not model IOS XR QoS policies at all. The
lab makes the result of the classification visible as BGP state and
routes: the class decides which of two BGP sessions crossing the router
can come up.

## Topology

| Node  | AS    | Router ID  | Links                                     |
| ----- | ----- | ---------- | ----------------------------------------- |
| xrv9k | none  |            | Gi0/0/0/0 10.0.1.0/31 to frr-a, policy in |
|       |       |            | Gi0/0/0/1 10.0.2.0/31 to frr-b            |
|       |       |            | Gi0/0/0/2 10.0.3.0/31 to frr-c, policy in |
| frr-a | 65001 | 10.255.0.1 | eth1 10.0.1.1/31                          |
| frr-b | 65002 | 10.255.0.2 | eth1 10.0.2.1/31                          |
| frr-c | 65003 | 10.255.0.3 | eth1 10.0.3.1/31                          |

xrv9k is IOS XRv 9000 6.0.1 (the `cisco_xrv9k` kind). It was chosen over
IOS XRv (`cisco_xrv`) because IOS XRv 6.0.1 accepts the policy-map but
does not install it on an interface (`Service Policy not installed`).
frr-a, frr-b and frr-c are FRR 10.7.1.

xrv9k runs no routing protocol. It forwards between its three connected
subnets, and the FRR nodes reach each other's subnets by static routes
through it. frr-b has eBGP multihop sessions (hold time 30 seconds) to
frr-a and frr-c, both of which cross xrv9k.

xrv9k's configuration:

```
class-map match-any NOT-CS2
 match not dscp ipv4 cs2
 end-class-map
!
policy-map DROP-NOT-CS2
 class NOT-CS2
  police rate 64 kbps
   conform-action drop
  !
 !
 class class-default
 !
 end-policy-map
```

`DROP-NOT-CS2` is applied inbound on the interfaces to frr-a and frr-c.
A policer whose conform action is drop drops every packet, at any rate.
IOS XRv 9000 6.0.1 has no bare `drop` action in a policy-map class.

frr-a sends its BGP packets with DSCP cs2 (`bgp session-dscp 16`). frr-c
uses FRR's default for BGP, cs6. The two are configured the same way in
every other respect.

| Session       | DSCP into xrv9k | Class on xrv9k | Expected      |
| ------------- | --------------- | -------------- | ------------- |
| frr-a - frr-b | cs2             | class-default  | Established   |
| frr-c - frr-b | cs6             | NOT-CS2        | dropped, down |

frr-a originates 192.0.2.0/24 and frr-c originates 198.51.100.0/24.
With negation, frr-b learns only 192.0.2.0/24. If the negation were
ignored, so that the class matched cs2, the outcome would be reversed:
frr-b would learn only 198.51.100.0/24. If the policy were ignored
altogether, frr-b would learn both.

xrv9k classifies only packets it forwards. Packets addressed to xrv9k
itself are not counted by the input policy. That is why the sessions are
between FRR nodes and cross xrv9k, and do not end on it.

The session between frr-b and frr-c stays down by design. `checks.yaml`
has no check for it, and none for the absence of 198.51.100.0/24.
`validate` has no IOS XR checks, so `checks.yaml` checks xrv9k from
the FRR side: the frr-a session and 192.0.2.0/24 on frr-b can only be
up if xrv9k forwards frr-a's packets.

## Results

xrv9k accepts the configuration and installs `DROP-NOT-CS2` on both
interfaces. Its `show policy-map interface` counters, which the
collection does not include, showed every packet in on the interface to
frr-a in class-default, none dropped, and every packet in on the
interface to frr-c in `NOT-CS2`, all dropped. The frr-a to frr-b session is
Established and frr-b learns 192.0.2.0/24 from frr-a. The frr-c to
frr-b session stays in Connect, and 198.51.100.0/24 is on no node but
frr-c. So the class matches cs6 and does not match cs2, as negation
implies. The result was the same each time the lab was brought up, and
after the sessions were cleared, after xrv9k's two policed interfaces
were shut and then restored, the one to frr-c first, and after frr-a's
session was held down while frr-c's retried.

Batfish files `match not dscp ipv4 cs2` as unsupported and the QoS
policy-map as not supported. It does not apply the input policy, and
predicts all four session ends Established. So it predicts
198.51.100.0/24 on frr-a and frr-b, and 192.0.2.0/24 on frr-c.
`test_main_rib_routes` and `test_bgp_rib_routes` on frr-a, frr-b and
frr-c are sickbayed for batfish/batfish#1835. A fix needs both halves:
Batfish must evaluate the negated match (batfish/batfish#1835), and it
must apply the IOS XR input QoS policy's drop to forwarded traffic
(batfish/batfish#10711).
