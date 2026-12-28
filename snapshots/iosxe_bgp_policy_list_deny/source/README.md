# iosxe_bgp_policy_list_deny

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) peering eBGP over one link. The lab records what IOS-XE does
when a route-map matches an `ip policy-list` that is `deny`, when one
`match policy-list` line names a `permit` list and a `deny` list, and
when it names a policy list that is not defined. Cases 7 and 8 test a
`deny` list that matches a route the rest of its clause does not match. Policy lists are the
construct of batfish/batfish#8761. `snapshots/iosxe_bgp_policy_list`
covers a single `permit` list.

```text
          10.0.12.0/24  GigabitEthernet2
  r1 -------------------------------------- r2
  AS 65001                                  AS 65002
  route-map TEST in                         advertises 27 /24s
                                            (static to Null0 + network)
```

r2 advertises 10.0.1.0/24, 10.0.2.0/24, 10.1.1-2.0/24, 10.2.1-4.0/24,
10.3.1-4.0/24, 10.4.1-4.0/24, 10.5.1.0/24, 10.6.1-4.0/24, 10.7.1-3.0/24
and 10.8.1-3.0/24. Its outbound route-map `OUT` prepends AS 65100 to
10.2.1.0/24 and 10.2.3.0/24, and AS 65200 to 10.8.2.0/24 and 10.8.3.0/24.

r1 applies route-map `TEST` inbound. Each clause matches one block
(prefix list `BLOCKn`, 10.n.0.0/16 le 24) and one `match policy-list`
line, and sets local preference 200 + 10n. Clauses 80 and 90 (cases 7
and 8) match `prefix-list P7X` and `as-path 2` (`_65200_`) in place of a
block, with a `deny` list each. Clause 900 matches everything
else and sets local preference 50. In `show ip bgp all` on r1, a route's
local preference therefore says which clause matched it, and a missing
route was rejected.

## What the device does

| Case | `match policy-list` (as the device stores it)    | Prefix: what it matches | r1       |
| ---- | ------------------------------------------------ | ----------------------- | -------- |
| 0    | `CONTROL` (permit, P0)                           | 10.0.1: P0              | 200      |
|      |                                                  | 10.0.2: none            | 50       |
| 1    | `DENY1` (deny, P1)                               | 10.1.1: P1              | rejected |
|      |                                                  | 10.1.2: none            | 50       |
| 2    | `DENY2` (deny, P2 and as-path `_65100_`)         | 10.2.1: both            | rejected |
|      |                                                  | 10.2.2: P2 only         | 50       |
|      |                                                  | 10.2.3: as-path only    | 50       |
|      |                                                  | 10.2.4: neither         | 50       |
| 3    | `DENY3 PERMIT3` (configured `PERMIT3 DENY3`)     | 10.3.1: PERMIT3 only    | 230      |
|      |                                                  | 10.3.2: both            | rejected |
|      |                                                  | 10.3.3: DENY3 only      | rejected |
|      |                                                  | 10.3.4: neither         | 50       |
| 4    | `DENY4 PERMIT4`                                  | 10.4.1: PERMIT4 only    | 240      |
|      |                                                  | 10.4.2: both            | rejected |
|      |                                                  | 10.4.3: DENY4 only      | rejected |
|      |                                                  | 10.4.4: neither         | 50       |
| 5    | `NOPE` (not defined)                             | 10.5.1                  | 50       |
| 6    | `A6PERMIT Z6DENY` (configured `Z6DENY A6PERMIT`) | 10.6.1: A6PERMIT only   | 260      |
|      |                                                  | 10.6.2: both            | rejected |
|      |                                                  | 10.6.3: Z6DENY only     | rejected |
|      |                                                  | 10.6.4: neither         | 50       |
| 7    | `DENY7` (deny, P7D); clause also `P7X`           | 10.7.1: DENY7 only      | rejected |
|      |                                                  | 10.7.2: DENY7 and P7X   | rejected |
|      |                                                  | 10.7.3: P7X only        | 50       |
| 8    | `DENY8` (deny, P8D); clause also `as-path 2`     | 10.8.1: DENY8 only      | rejected |
|      |                                                  | 10.8.2: DENY8, as-path  | rejected |
|      |                                                  | 10.8.3: as-path only    | 50       |

In words:

- The policy list and the clause's own `match ip address prefix-list` are
  ANDed (case 0).
- A `deny` policy list whose match lines all match a route rejects the
  route: route-map evaluation does not go on to clause 900. A `deny` list
  that does not match a route does not match it either, so the clause
  does not match and evaluation goes on (cases 1 and 2).
- The rejection does not depend on the clause's other match lines. In
  cases 7 and 8, 10.7.1 and 10.8.1 fail the clause's other match (prefix
  list P7X, as-path list 2) and are rejected all the same, as are 10.7.2
  and 10.8.2, which pass it. A route that passes the other match but not
  the `deny` list (10.7.3, 10.8.3) does not match the clause and gets 50.
  The running config keeps the match lines in the order configured: the
  prefix-list or as-path line, then `match policy-list`.
- The match lines of one policy list are ANDed (case 2): the route is
  rejected only when it matches both lines.
- In one `match policy-list` line with a `permit` and a `deny` list, a
  route that the `deny` list matches is rejected, whether or not the
  `permit` list matches it. A route that only the `permit` list matches
  matches the clause (cases 3, 4 and 6).
- The device sorts the names on a `match policy-list` line
  alphabetically: `PERMIT3 DENY3` is stored as `DENY3 PERMIT3`, and
  `Z6DENY A6PERMIT` as `A6PERMIT Z6DENY`. Case 6 has the `permit` list
  first after sorting and gives the same result as cases 3 and 4, where
  the `deny` list is first, so the order of the names does not change the
  result.
- A reference to an undefined policy list matches nothing (case 5).

The configs are in `configs/r1.cfg` and `configs/r2.cfg`. What the device
accepted is in the collected `configs/r1/show_running-config.txt`, and the
routes are in `show/r1/show_ip_bgp_all.txt` and `show/r1/show_ip_route.txt`.

## Startup configs

r1's config has `no bgp route-map-cache`. With the default
`bgp route-map-cache`, r1 at times stopped applying route-map TEST as
configured: after a link flap or a withdraw and re-advertisement from r2,
every prefix but 10.8.1.0/24 got local preference 50, including those its
policy lists reject. A hard reset of the session did not undo it; changing
the route-map did. It happened on two of two boots, after different
disturbances. With the cache off, the result was the same on every trial
and after every disturbance.

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires the link and both BGP sessions up, and the 15
routes r1 accepts present in r1's routing table. No check type tests that
a route is absent, so the absence of the twelve rejected routes is recorded
only in the collected output.

## Batfish

Batfish does not model `ip policy-list` on IOS (batfish/batfish#8761). It
reports the `match` lines under `ip policy-list` as unrecognized syntax,
so every `match policy-list` matches every route. It predicts that r1
accepts all 27 prefixes, each with the local preference of the clause its
other match line selects (200 to 280). `validation/sickbay.yaml` records the failures this
causes on r1.
