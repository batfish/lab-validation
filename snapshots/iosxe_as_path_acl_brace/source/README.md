# iosxe_as_path_acl_brace

Four Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running eBGP. The lab records what IOS-XE does with a `{` in an
AS-path access-list regex, the construct of batfish/batfish#10617. The
router `dut` has `ip as-path access-list 1 deny {`, and IOS-XE reads the
`{` as a literal character.

The access list on `dut`:

```text
ip as-path access-list 1 deny {
ip as-path access-list 1 permit .*
```

IOS prints an AS_SET in braces (`64512 {65003,65004}`), and its regex
syntax does not make `{` special, so this list denies every AS path with an
AS_SET in it and permits the rest.

```text
                              n3  AS 65004
                               | Gi4  10.0.3.0/24
        10.0.2.0/24  Gi3       |    Gi2  10.0.1.0/24
  n2 ------------------------ n1 ------------------------ dut
  AS 65003                    AS 64512                    AS 65000
```

- n2 originates 198.51.100.0/25 and n3 originates 198.51.100.128/25
  (loopbacks).
- n1 originates 192.0.2.0/24 (a static route to Null0) and aggregates the
  two /25s with `aggregate-address 198.51.100.0 255.255.255.0 as-set
summary-only`. The aggregate's AS path is `{65003,65004}`, and n1 sends
  dut only the /24.
- dut applies route-map FROM-N1 inbound from n1. Entry 10 matches
  AS-path list 1 and sets local-preference 200. Entry 20 matches
  everything else and sets local-preference 150. Both routes are kept, and
  the local preference shows how list 1 matched each one.

The AS_SET has two ASes on purpose. IOS prints a one-AS set in braces
too (`{65003}`). Batfish's AS path holds a single AS in the same way
whether it came from a set or a sequence, and prints it with no braces. A
two-AS set is one that Batfish can be given as input and that it prints
in braces.

## What the device does

| Prefix at dut   | AS path               | List 1 | Local preference |
| --------------- | --------------------- | ------ | ---------------- |
| 192.0.2.0/24    | `64512`               | permit | 200              |
| 198.51.100.0/24 | `64512 {65003,65004}` | deny   | 150              |

So IOS-XE reads `{` as a literal character that matches the brace that
opens the AS_SET. `show ip as-path-access-list` prints the line as it was
entered, and `show ip bgp regexp {` lists only the aggregate. The result
stayed the same after a hard clear of dut's session, after a clear of
n1's session toward dut, and after n1's sessions with n2 and n3 were shut
and brought back one at a time (n3 first), which rebuilt the aggregate.

n2 and n3 do not install the aggregate that n1 sends back to them, because
their own AS is in its AS_SET.

Batfish does not apply `as-set` to this aggregate
(batfish/batfish#10941): its AS path there is empty. Once
batfish/batfish#10617 is fixed, the data-plane tests compare the routes,
and that difference is expected to fail some of them.

## Validation

`validation/routing_policy_matches.json` has one case for each route: it
gives dut's FROM-N1 the route as dut received it and expects
local-preference 150 for the AS_SET path and 200 for the other.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF, which appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires all six BGP session ends to be up and both /25s on
n1. It also requires the AS_SET on n1's aggregate and, on dut, the AS path
and local preference of each route as in the table above. It collects
`show ip bgp <prefix>` for both routes, `show ip as-path-access-list` and
`show ip bgp regexp {` on dut.
