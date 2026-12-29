# junos_inet6_filter_references

Which firewall filters vJunos-router 25.4R1.12 applies when they are
defined under `firewall family inet6` and referenced from an interface
with `family inet6 filter input|output`. The lab is for
batfish/batfish#6304, in which Batfish reported such a filter, applied
as lo0.0's IPv6 input filter, as an unused structure.

    r1 ge-0/0/0 -- r2 ge-0/0/0   2001:db8:12::/127

r1 (AS 65001) and r2 (AS 65002) run eBGP over IPv6 between their link
addresses. r2 advertises static 2001:db8:22::/48 to r1.

r1's filters:

| Filter         | Defined under           | Referenced by                                |
| -------------- | ----------------------- | -------------------------------------------- |
| `6PROTECTHOST` | `firewall family inet6` | `lo0 unit 0 family inet6 filter input`       |
| `6EGRESS`      | `firewall family inet6` | `ge-0/0/0 unit 0 family inet6 filter output` |
| `6UNUSED`      | `firewall family inet6` | nothing                                      |
| `V4PROTECT`    | `firewall family inet`  | `lo0 unit 0 family inet filter input`        |

`6PROTECTHOST` accepts BGP from the addresses in prefix-list
`6BGP-PEERS` (r2's link address) and ICMPv6, and discards every other
IPv6 packet addressed to r1, whichever interface it arrives on.

On the device `show interfaces filters` lists `6PROTECTHOST` as lo0.0's
inet6 input filter, `V4PROTECT` as lo0.0's inet input filter, and
`6EGRESS` as ge-0/0/0.0's inet6 output filter. No interface lists
`6UNUSED`. The eBGP session is Established, so the filter passes BGP
from r2. `show firewall` lists every filter that is defined, `6UNUSED`
too, so it does not tell which ones are applied; `show interfaces
filters` does. Deactivating `family inet6 filter` on lo0.0 takes
`6PROTECTHOST` off lo0.0 in `show interfaces filters`, and activating it
puts it back.

The test that compares this with Batfish is `test_unused_structures`:
each firewall filter Batfish reports unused must not be one that
`show interfaces filters` lists. `6UNUSED` is the control: the device
does not apply it, and Batfish should report it unused.

`checks.yaml` checks that the eBGP session is Established on both ends
and that r1 has 2001:db8:22::/48 from r2.

What to read: `show/r1/show_interfaces_filters_|_display_json.txt` for
the filters each logical interface applies, and
`configs/r1/show_configuration_|_display_set.txt` for the filters and
their references.

## Build

Built with `lab_builder` (see `infra/README.md`).
