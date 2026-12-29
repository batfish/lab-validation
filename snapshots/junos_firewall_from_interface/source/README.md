# junos_firewall_from_interface

What vJunos-router 25.4R1.12 does with the firewall filter match
conditions `from interface` and `from interface-group` /
`from interface-group-except` (batfish/batfish#6186), in a filter
applied as the input filter of several interfaces.

    r1 ge-0/0/n -- r2 ge-0/0/n   10.0.n.0/31, n = 0..9

r1 (AS 65001) and r2 (AS 65002) have one eBGP session per link. Over
link n, r2 advertises only static 10.100.n.0/24.

Every `ge-0/0/n.0` on r1 has `family inet filter input IFMATCH`, and some
are put in an interface group with `family inet filter group`. IFMATCH has
one term per link, `CASEn`, which accepts TCP port 179 to r1's address on
link n (`destination-address 10.0.n.0/32`) if its interface condition
also matches. A later term, `DENY-BGP`, discards all other TCP port 179,
and `DEFAULT` accepts the rest. So the session over link n is Established,
and r1 has 10.100.n.0/24, exactly when `CASEn`'s interface condition
matches packets received on `ge-0/0/n.0`.

| Link | r1 interface group | `CASEn` condition                 | On the device        |
| ---- | ------------------ | --------------------------------- | -------------------- |
| 0    | none               | `interface ge-0/0/0.0`            | matches: Established |
| 1    | 1                  | `interface-group 1`               | matches: Established |
| 2    | none               | `interface ge-0/0/2` (no unit)    | matches: Established |
| 3    | 2                  | `interface-group-except 1`        | matches: Established |
| 4    | none               | `interface-group-except 1`        | matches: Established |
| 5    | 1                  | `interface ge-0/0/0.0` (another)  | no match: stays down |
| 6    | none               | `interface ge-0/0/6.*` (wildcard) | matches: Established |
| 7    | none               | `interface ge-0/0/2` (another)    | no match: stays down |
| 8    | 1                  | `interface-group-except 1`        | no match: stays down |
| 9    | none               | `interface-group 1`               | no match: stays down |

So on the device the physical interface name `ge-0/0/2` matches packets
received on its unit `ge-0/0/2.0` (link 2) and not packets received on
another interface (link 7). `interface-group-except 1` matches packets
received on an interface that is in no group (link 4), as well as on one
in another group (link 3), and not on one in group 1 (link 8). And
`interface-group 1` does not match an interface in no group (link 9).
Links 5, 7, 8 and 9 are the negative controls: their sessions stay in
Connect/Active on both ends and r1 has no route for 10.100.n.0/24.
Deactivating the input filter on r1's ge-0/0/n.0 brings each of those
sessions up, and activating it again takes the session down. Neither
commit nor `show configuration` prints a warning for any IFMATCH term.

The sessions over links 5, 7, 8 and 9 stay down by design, so
`checks.yaml` has no check for them. `checks.yaml` checks the other six
sessions on both ends and r1's route for each of their prefixes.
