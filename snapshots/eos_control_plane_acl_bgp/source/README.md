# eos_control_plane_acl_bgp: an EOS control-plane ACL decides which BGP sessions come up

Two Arista cEOS routers (4.36.0.1F), two parallel links, one eBGP session on
each. r2 applies the extended ACL `CPP-BGP` to its control plane
(`system control-plane` / `ip access-group CPP-BGP in`). The ACL denies BGP
to and from 10.0.0.2 (r1's end of session B) and permits everything else.
This lab is for batfish/batfish#10721.

```
r1 (AS 65001)                                     r2 (AS 65002)
Loopback0 1.1.1.1/32                              Loopback0 2.2.2.2/32
Loopback1 11.11.11.11/32                          Loopback1 22.22.22.22/32
Ethernet1 10.0.0.0/31 --- session A ------------- Ethernet1 10.0.0.1/31
Ethernet2 10.0.0.2/31 --- session B ------------- Ethernet2 10.0.0.3/31
```

```
ip access-list CPP-BGP
   10 deny tcp host 10.0.0.2 any eq bgp
   20 deny tcp host 10.0.0.2 eq bgp any
   30 permit ip any any
```

Each router advertises its Loopback0 only over session A and its Loopback1
only over session B (outbound route-maps `TO-A` and `TO-B`). So whether
session B is up shows in the RIBs: with B up, r1 has 22.22.22.22/32 via
10.0.0.3 and r2 has 11.11.11.11/32 via 10.0.0.2.

The lab uses no `ttl` or `tracked` clause, so that the result does not depend
on batfish/batfish#8232. `eos_acl_ttl_tracked` covers those clauses.

## What the device does

- **Session A is Established** and carries 1.1.1.1/32 to r2 and 2.2.2.2/32
  to r1. Line 30 permits its packets.
- **Session B stays in Connect, by design**, at both ends. In r2's
  `show ip bgp neighbors` its TCP state is `SYN-SENT`. Lines 10 and 20 deny
  its packets in both directions. B has no check in `checks.yaml`.
- Neither router has the other's Loopback1 route.

On a live lab, `show ip access-lists CPP-BGP` on r2 reports the ACL as
"Active on Ingress: control-plane(default VRF)" and counts hits on lines 10
and 20. If `ip access-group CPP-BGP in` is removed from `system
control-plane`, session B comes up within seconds and both Loopback1 routes
are installed. If it is put back and the sessions are cleared, B goes back
to Connect. The result is the same every time the lab is brought up, after
`clear ip bgp *` on either router, after flapping the links in either order,
and after shutting the neighbors and bringing them back in either order.

## What Batfish does

Batfish reports `system control-plane` and `ip access-group CPP-BGP in` as
unrecognized syntax. It does not apply the control-plane ACL to BGP, so it
brings session B up and installs 11.11.11.11/32 on r2 and 22.22.22.22/32 on
r1, which the device does not have (batfish/batfish#10721).
`validation/sickbay.yaml` lists the tests this makes fail.
`validation/parse_warnings.yaml` lists the two control-plane lines as
lines Batfish must recognize.
