# iosxr_qos_police_drop

Tests what IOS XR does with forwarded traffic that an input QoS policy
polices with `conform-action drop`. batfish/batfish#10711 reports that
Batfish does not apply IOS XR input QoS policies (it files the policy-map
as "Policy map of type qos is not supported") and so forwards traffic the
device drops. The lab makes the drop visible as BGP state and routes: the
policy decides which of two BGP sessions crossing the router can come up.

The class-map uses a plain, positive match (`match dscp ipv4 cs6`). To match
the device, Batfish has to model the policy's drop and the DSCP of the BGP
sessions (batfish/batfish#10786).
The lab `iosxr_class_map_match_not` has the same topology with a negated
match (`match not dscp ipv4 cs2`), which also needs batfish/batfish#1835.

## Topology

| Node  | AS    | Router ID  | Links                                     |
| ----- | ----- | ---------- | ----------------------------------------- |
| xrv9k | none  |            | Gi0/0/0/0 10.0.1.0/31 to frr-a, policy in |
|       |       |            | Gi0/0/0/1 10.0.2.0/31 to frr-b            |
|       |       |            | Gi0/0/0/2 10.0.3.0/31 to frr-c, policy in |
| frr-a | 65001 | 10.255.0.1 | eth1 10.0.1.1/31                          |
| frr-b | 65002 | 10.255.0.2 | eth1 10.0.2.1/31                          |
| frr-c | 65003 | 10.255.0.3 | eth1 10.0.3.1/31                          |

xrv9k is IOS XRv 9000 6.0.1 (the `cisco_xrv9k` kind). IOS XRv
(`cisco_xrv`) 6.0.1 accepts the policy-map but does not install it on an
interface (`Service Policy not installed`). frr-a, frr-b and frr-c are
FRR 10.7.1.

xrv9k runs no routing protocol. It forwards between its three connected
subnets, and the FRR nodes reach each other's subnets by static routes
through it. frr-b has eBGP multihop sessions (hold time 30 seconds) to
frr-a and frr-c, both of which cross xrv9k.

xrv9k's QoS configuration:

```
class-map match-any CS6
 match dscp ipv4 cs6
 end-class-map
!
policy-map DROP-CS6
 class CS6
  police rate 64 kbps
   conform-action drop
  !
 !
 class class-default
 !
 end-policy-map
```

`DROP-CS6` is applied inbound on the interfaces to frr-a and frr-c. A
policer whose conform action is drop drops every packet, at any rate.
IOS XRv 9000 6.0.1 has no bare `drop` action in a policy-map class.

frr-a sends its BGP packets with DSCP cs2 (`bgp session-dscp 16`). frr-c
uses FRR's default for BGP, cs6. The two are configured the same way in
every other respect, and the same policy is applied on both of xrv9k's
interfaces to them, so the frr-a session is the control: it shows that
xrv9k forwards between the FRR nodes and that only the DSCP differs.

| Session       | DSCP into xrv9k | Class on xrv9k | Expected      |
| ------------- | --------------- | -------------- | ------------- |
| frr-a - frr-b | cs2             | class-default  | Established   |
| frr-c - frr-b | cs6             | CS6            | dropped, down |

frr-a originates 192.0.2.0/24 and frr-c originates 198.51.100.0/24. With
the policy applied, frr-b learns only 192.0.2.0/24. If the policy were
ignored, frr-b would learn both.

xrv9k classifies only packets it forwards. Packets addressed to xrv9k
itself are not counted by the input policy. That is why the sessions are
between FRR nodes and cross xrv9k, and do not end on it.

The session between frr-b and frr-c stays down by design. `checks.yaml`
has no check for it, and none for the absence of 198.51.100.0/24.
`validate` has no IOS XR checks, so `checks.yaml` checks xrv9k from the
FRR side: the frr-a session and 192.0.2.0/24 on frr-b can only be up if
xrv9k forwards frr-a's packets.

## Results

xrv9k accepts the configuration and installs `DROP-CS6` on both
interfaces. Its `show policy-map interface ... input` counters, which
the collection does not include, showed no class-default packet dropped
on the interface to frr-a, and every packet on the interface to frr-c
counted in `CS6`, under `Policed(conform)`, and dropped. In one reading,
one packet on the interface to frr-a was also counted in `CS6` and
dropped; the frr-a session stayed up. A ping from frr-c to frr-b (DSCP 0) crosses xrv9k. The frr-a to frr-b session is Established and frr-b
learns 192.0.2.0/24 from frr-a. The frr-c to frr-b session stays in
Connect, and 198.51.100.0/24 is on no node but frr-c. The result was the
same each time the lab was brought up, after the sessions were cleared,
after xrv9k's two policed interfaces were shut and then restored, the
one to frr-c first, after frr-a's session was held down while frr-c's
retried, and after both were held down and frr-c's was released first.

Batfish applies the input policy's drop to forwarded traffic. It checks BGP
sessions with DSCP 0, which the policy permits, and predicts all four
session ends Established. So it predicts 198.51.100.0/24 on frr-a and
frr-b, and 192.0.2.0/24 on frr-c. `test_main_rib_routes` and
`test_bgp_rib_routes` on frr-a, frr-b and frr-c, and `test_bgp_sessions` on
frr-b and frr-c, are sickbayed for batfish/batfish#10786.
