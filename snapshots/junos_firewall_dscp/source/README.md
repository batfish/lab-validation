# junos_firewall_dscp

What vJunos-router 25.4R1.12 does with the firewall filter match
conditions `from dscp` and `from dscp-except` (batfish/batfish#7950), in
a filter applied as the input filter of several interfaces, written in
each form the device accepts. It also shows what DSCP Junos puts on the
BGP packets it sends.

    r1 ge-0/0/n -- r2 ge-0/0/n   10.0.n.0/31, n = 0..8

r1 (AS 65001) and r2 (AS 65002) have one eBGP session per link. Over
links 0 to 7, r2 advertises only static 10.100.n.0/24, and r1 advertises
nothing. Over link 8, r1 advertises only static 10.200.8.0/24, and r2
advertises nothing.

r2 has `class-of-service host-outbound-traffic dscp-code-point 000000`,
so every packet it originates, BGP included, has DSCP 0. r1 has no such
setting and marks its BGP packets with the Junos default, CS6 (DSCP 48,
ToS 0xc0).

On r1, `ge-0/0/0.0` to `ge-0/0/7.0` have `family inet filter input
DSCP-MATCH`. DSCP-MATCH has one term per link, `CASEn`. It accepts TCP
port 179 to r1's address on link n (`destination-address 10.0.n.0/32`)
if its dscp condition also matches. A later term, `DENY-BGP`, discards
all other TCP port 179, and `DEFAULT` accepts the rest. So the session
over link n is Established, and r1 has 10.100.n.0/24, exactly when
`CASEn`'s condition matches r2's packets, which carry DSCP 0.

| Link | `CASEn` condition         | On the device        |
| ---- | ------------------------- | -------------------- |
| 0    | `dscp 0` (decimal)        | matches: Established |
| 1    | `dscp be` (built-in name) | matches: Established |
| 2    | `dscp 0x0` (hexadecimal)  | matches: Established |
| 3    | `dscp b000000` (binary)   | matches: Established |
| 4    | `dscp 0-7` (range)        | matches: Established |
| 5    | `dscp [ ef be ]` (list)   | matches: Established |
| 6    | `dscp ef` (46)            | no match: stays down |
| 7    | `dscp-except be`          | no match: stays down |

On r2, `ge-0/0/8.0` has `family inet filter input CS6-MATCH`, built the
same way with one term, `CASE8`, which matches `dscp cs6`. The session
over link 8 is Established, and r2 has r1's 10.200.8.0/24. So r1's BGP
packets carry DSCP 48 (CS6), and not 0.

So on the device the hexadecimal (`0x0`), binary (`b000000`) and range
(`0-7`) forms match a packet of DSCP 0, as the decimal value and the
built-in name do, and `dscp-except be` does not. The sessions show
nothing about which other code points these forms match.

Deactivating r1's filter on ge-0/0/6 and ge-0/0/7 brings those two
sessions up. Deactivating r2's host-outbound-traffic setting and
clearing the sessions brings link 7 up (r2's packets then carry CS6,
which `dscp-except be` matches). The setting reaches only connections
opened after it changes, so a session that is already up keeps its
packets' old marking until it is cleared.

Committing the filters prints `warning: requires 'L2 and L3 Filters'
license`; the filters are enforced all the same.

Some forms do not commit: `dscp nc1` and `dscp nc2` ("is not a valid
keyword", although they are built-in names in class-of-service), a name
defined under `class-of-service code-point-aliases dscp`, and any value
over 63, such as `dscp 64` or `dscp 110000` ("exceeds field maximum
63"). A leading zero is decimal: `dscp 060` is 60, and does not match
DSCP 48.

The sessions over links 6 and 7 stay down by design, so `checks.yaml`
has no check for them. `checks.yaml` checks that the sessions over links
0 to 5 and 8 are Established on both ends, that r1 has 10.100.n.0/24 for
n = 0 to 5, and that r2 has 10.200.8.0/24. Its last checks run
`commit check` on r1 with `dscp nc1`, a `code-point-aliases` name,
`dscp 64` and `dscp 110000`, see that each is refused, and roll back.

What to read: `show/r1/show_bgp_neighbor_|_display_json.txt` and
`show/r2/show_bgp_neighbor_|_display_json.txt` for the state of each
session, and `show/r1/show_route_|_display_json.txt` and
`show/r2/show_route_|_display_json.txt` for the BGP routes each has.

## Build

Built with `lab_builder` (see `infra/README.md`).
