# eos_acl_ttl_tracked: `ttl` and `tracked` clauses in an EOS IPv4 ACL

Two Arista cEOS routers (4.36.0.1F), three parallel links, one eBGP
session on each. r2 applies the extended ACL `CPP-BGP` to its control
plane (`system control-plane` / `ip access-group CPP-BGP in`). The ACL's
permit lines use two optional clauses that batfish/batfish#8232 is about:
`ttl eq 255` and `tracked`.

```
r1 (AS 65001)                                      r2 (AS 65002)
Ethernet1 10.0.0.0/31 --- session A (GTSM) ------- Ethernet1 10.0.0.1/31
Ethernet2 10.0.0.2/31 --- session B -------------- Ethernet2 10.0.0.3/31
Ethernet3 10.0.0.4/31 --- session C -------------- Ethernet3 10.0.0.5/31
Loopback0 1.1.1.1/32                               Loopback0 2.2.2.2/32
```

```
ip access-list CPP-BGP
   10 permit tcp any any eq bgp ttl eq 255
   20 permit tcp any eq bgp any ttl eq 255
   30 permit tcp host 10.0.0.4 eq bgp host 10.0.0.5 tracked
   40 deny tcp any any eq bgp
   50 deny tcp any eq bgp any
   60 permit ip any any
```

- Session A has `neighbor ... ttl maximum-hops 1` (GTSM) on both ends, so
  its BGP packets carry TTL 255.
- Session B and session C are plain eBGP, so their packets carry TTL 1.
- Only session A carries routes (the two loopbacks). B and C have
  `route-map DENY-ALL` in and out, so whether they are up does not change
  any RIB.

The ACL is applied to the control plane because cEOS does not enforce an
interface ACL (`ip access-group` under `interface Ethernet1`) on traffic
addressed to the router itself: with `CPP-BGP` on r2's Ethernet interfaces
all three sessions came up and the ACL's counters stayed at zero. cEOS also
reports that `tracked` is "not supported in data-plane" and ignored by
hardware in an interface ACL. The control-plane ACL is enforced, and EOS's
own default control-plane ACL uses both clauses (`permit ip any any
tracked`, `permit tcp any any eq mlag ttl eq 255`).

## What the device does

- **Session A is Established.** Its packets have TTL 255, so lines 10 and
  20 permit them.
- **Session B stays in Connect, by design.** Its packets have TTL 1, so
  lines 10 and 20 do not match. Lines 40 and 50 deny them in both
  directions. A and B differ only in their TTL. B has no check in
  `checks.yaml`.
- **Session C is Established.** r1's connection attempts to r2 port 179
  are new connections, so line 30 does not match them, and line 40 denies
  them. r2's own connection to 10.0.0.4 port 179 succeeds, because line 30
  (`tracked`) permits r1's replies to it. `show ip bgp neighbors` shows
  r2 as the side that opened C: its remote port is 179 and its local port
  is ephemeral.

`show/r2/show_ip_bgp_neighbors_vrf_all_|_json.txt` records each session's
state, its `ttl`, and its local and remote ports. The lab gives the same
result every time it is brought up, and after the sessions are cleared or
flapped from either side. Reading `show ip access-lists CPP-BGP` on a live
lab shows hits on lines 10, 20, 30, 40 and 50. That command is not one of
the collected commands.

`validation/filter_matches.json` turns these into packets for
`test_filter_matches`. Batfish's packet headers have no TTL and no
connection state, so each case is a packet as the device sees it on its
link:

| packet (into r2's control plane)   | device | why                             |
| ---------------------------------- | ------ | ------------------------------- |
| tcp 10.0.0.0:40000 -> 10.0.0.1:179 | PERMIT | session A, TTL 255: line 10     |
| tcp 10.0.0.0:179 -> 10.0.0.1:40000 | PERMIT | session A, TTL 255: line 20     |
| tcp 10.0.0.2:179 -> 10.0.0.3:40000 | DENY   | session B, TTL 1: line 50       |
| tcp 10.0.0.2:40000 -> 10.0.0.3:179 | DENY   | session B, TTL 1: line 40       |
| tcp 10.0.0.4:179 -> 10.0.0.5:40000 | PERMIT | session C, reply to r2: line 30 |

Port 40000 stands in for the ephemeral port, which changes every time the
session comes up. No ACL line matches on it. Either router may be the one
that opens session A, so it has a case for each direction.

## What Batfish does

Batfish does not model packet TTLs or connection tracking. It warns about
each line with `ttl` or `tracked` and converts the line into one that
never matches. So it gives DENY for the session A and session C packets
above (line 40 or 50), where the device permits them
(batfish/batfish#8232).

Batfish does not apply an Arista control-plane ACL when it decides which
BGP sessions come up, so it brings up all three sessions
(batfish/batfish#10721). That is why
only session A carries routes: the RIB tests compare the same routes
whichever sessions are up.
