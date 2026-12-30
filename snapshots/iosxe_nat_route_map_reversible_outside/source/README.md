# iosxe_nat_route_map_reversible_outside

A Cisco IOS-XE router (CSR1000v 17.3.8a) admits a connection opened from
outside to a dynamic inside source NAT address chosen by a route-map when
the rule has `reversible` and an inside address holds the pool's entry,
and not when the rule lacks the keyword. Batfish does not recognize the
keyword (batfish/batfish#7137).

csr1's two rules are:

```
ip nat inside source route-map RM_A pool POOL_A reversible
ip nat inside source route-map RM_B pool POOL_B
```

It is a lab for batfish/batfish#7137. `iosxe_nat_route_map_reversible`
shows only connections opened from inside; this lab opens them from
outside.

## Topology

```
r1 (FRR, AS 65001)            r3 (FRR, AS 65003)
 eth1 203.0.113.1, .11         eth1 203.0.113.130, .131
   |  203.0.113.0/25             |  203.0.113.128/25
 Gi2 .2 (nat outside)          Gi4 .129 (nat outside)
   +----------- csr1 -----------+
             Gi3 10.1.2.1 (nat inside)
               |  10.1.2.0/24
             eth1 10.1.2.10
           r2 (FRR, AS 65002)
```

csr1's NAT has two rules, each with its own ACL, route-map, and one-address
pool:

| rule | route-map matches            | pool                  | `reversible` |
| ---- | ---------------------------- | --------------------- | ------------ |
| A    | 10.1.1.1 (A1), 10.1.1.2 (A2) | POOL_A 198.51.100.100 | yes          |
| B    | 10.1.3.1 (B1), 10.1.3.2 (B2) | POOL_B 198.51.100.200 | no           |

The four inside addresses are on r2's loopback and stand for separate inside
hosts. r1 and r3 have static routes to 198.51.100.0/24 via csr1, and no
route to r2's real addresses.

Sessions (all eBGP multihop):

| session | opened by             | to                    | csr1 rule | result |
| ------- | --------------------- | --------------------- | --------- | ------ |
| in-A    | r2 from A1 10.1.1.1   | r1 203.0.113.1        | A         | up     |
| in-B    | r2 from B1 10.1.3.1   | r1 203.0.113.11       | B         | up     |
| out-A   | r3 from 203.0.113.130 | POOL_A 198.51.100.100 | A         | up     |
| out-B   | r3 from 203.0.113.131 | POOL_B 198.51.100.200 | B         | down   |

r1 only listens (`bgp listen range`). r2 is `passive` toward r3 and names
A1 and B1 as the local addresses of the sessions from r3. r3 is a second
outside router because an FRR router cannot have two neighbors with one
address: r1 already has POOL_A and POOL_B as the (translated) addresses of
in-A and in-B. csr1 does not translate the BGP NEXT_HOP attribute, so r2's
outbound route-maps set the next hop of the routes it sends to the pool
address of each session. r1 advertises 192.0.2.1/32, r2 10.20.1.0/24 and r3
192.0.2.3/32.

Two configuration lines are for models of the network rather than for the
device. Neither changes what the device does:

- r1's `bgp listen range 10.0.0.0/8` holds r2's real addresses, which no
  packet reaching r1 carries. It is there so that a model that picks a
  session's listener by the initiator's untranslated address considers r1.
- r2's loopback also holds 198.51.100.100/32 and 198.51.100.200/32. csr1 has
  no route to them, so no packet reaches r2 with either as its destination.
  They are there so that a model that picks a session's listener by the
  address the initiator connects to considers r2 for r3's sessions. Each
  session then stands or falls by csr1's translation of its destination.

## What the device does

In-A and in-B come up through their translations. For rule A, csr1 holds a
simple entry `198.51.100.100 <-> 10.1.1.1` beside in-A's TCP entry. For
rule B, it holds only in-B's TCP entry and no simple entry
(`show/csr1/show_ip_nat_translations_verbose.txt`):

```
Pro  Inside global         Inside local          Outside local         Outside global
---  198.51.100.100        10.1.1.1              ---                   ---
tcp  198.51.100.100:179    10.1.1.1:179          203.0.113.130:37897   203.0.113.130:37897
tcp  198.51.100.100:44543  10.1.1.1:44543        203.0.113.1:179       203.0.113.1:179
tcp  198.51.100.200:36231  10.1.3.1:36231        203.0.113.11:179      203.0.113.11:179
```

1. **POOL_A (reversible), after A1 has opened in-A.** Out-A comes up. csr1
   translates its destination 198.51.100.100 to A1 10.1.1.1, the inside
   address that holds the pool's entry. r2 shows the session's local
   address as 10.1.1.1, port 179 (`show/r2/vtysh_-c_'show_bgp_neighbors_json'.txt`),
   and r3 and r2 learn each other's prefix over it.
2. **POOL_A (reversible) before any inside address has sent traffic.** This
   cannot be held in the same snapshot. With every session shut down and
   `clear ip nat translation *`, r3's out-A was then let try for 90 seconds
   alone. It stayed `Active`, and csr1 created no entry (no out-to-in drop
   was counted either):

   ```
   csr1# show ip nat translations
   Total number of translations: 0
   csr1# show ip nat statistics
   Total active translations: 0 (0 static, 0 dynamic; 0 extended)
   [Id: 1] route-map RM_A pool POOL_A refcount 0
           type generic, total addresses 1, allocated 0 (0%), misses 0
   ```

   An outside host reaches only an inside address that already holds an
   entry; csr1 does not create one for a connection opened from outside.
   Once in-A was let up again, out-A came up within its next connect retry.

3. **POOL_B (no reversible), after B1 has opened in-B.** Out-B stays down
   (`Active` on r3; r2 never sees it). csr1 holds no simple entry for
   POOL_B, so without `reversible` the TCP entry that in-B created does not
   admit a connection opened from outside. The behavior in case 1 comes from
   the keyword.

Out-B stays down by design. `checks.yaml` asserts it with
`bgp_peer_not_established`.

## What Batfish should show

- `test_recognized_lines`: csr1's NAT line for RM_A, with `reversible`,
  must not be reported as unrecognized (`validation/parse_warnings.yaml`).
- `test_main_rib_routes` and `test_bgp_rib_routes`:
  - r3 should have 10.20.1.0/24 and 192.0.2.1/32 via 198.51.100.100 (out-A).
  - r2 should have 192.0.2.3/32 via 203.0.113.130 (out-A) and 192.0.2.1/32
    via 203.0.113.1 (in-A).
  - r1 should have 10.20.1.0/24 and 192.0.2.3/32 via both 198.51.100.100
    and 198.51.100.200.

  A model that drops the `reversible` rule misses in-A and out-A. A model
  that does not translate the destination of a connection opened from
  outside misses out-A. A model that translated it for POOL_B as well would
  bring up out-B, and r3 would have routes via 198.51.100.200.
