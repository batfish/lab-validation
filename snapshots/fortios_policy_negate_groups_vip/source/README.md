# fortios_policy_negate_groups_vip: negated policy fields with groups, other protocols, and a VIP

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3)
between two FRR hosts. Three firewall policies from port2 to port3 each
negate one match field (`set srcaddr-negate enable` or
`set service-negate enable`), the construct of batfish/batfish#10569.
`fortios_policy_negate` shows a negated field of one object. This lab asks
what a negated field matches when it has several objects, one of them an
address group with an excluded member, when the negated service is TCP
and the packet is another protocol, and when the policy's destination is a
virtual IP.

```text
  h2 eth1 192.0.2.2 --- port2 192.0.2.1  fgt  198.51.100.1 port3 --- eth1 198.51.100.10 h3
```

Objects:

| name       | kind          | value                                                |
| ---------- | ------------- | ---------------------------------------------------- |
| `net_a`    | address       | 192.0.2.128/26                                       |
| `net_b`    | address       | 192.0.2.64/26                                        |
| `net_b_ex` | address       | 192.0.2.64/28                                        |
| `grp_b`    | address group | member `net_b`, `exclude enable`, exclude `net_b_ex` |
| `server`   | address       | 198.51.100.10/32                                     |
| `server3`  | address       | 198.51.100.30/32                                     |
| `vip1`     | VIP           | extip 198.51.100.50, mappedip 198.51.100.51          |

Policies, in this order, all `action accept`:

| policy | name                 | srcaddr                      | dstaddr   | service                       |
| ------ | -------------------- | ---------------------------- | --------- | ----------------------------- |
| 1      | `SRC-NEGATE-GRP`     | **not** (`net_a` or `grp_b`) | `server`  | `HTTPS-443` (tcp/443)         |
| 2      | `SERVICE-NEGATE-TCP` | `all`                        | `server3` | **not** `TCP-22` (tcp/22)     |
| 3      | `SERVICE-NEGATE-VIP` | `all`                        | `vip1`    | **not** `TCP-8080` (tcp/8080) |

No other policy exists, so traffic that no policy matches meets the
implicit deny (policy 0).

## What the device does

The FortiGate's own policy lookup (`diagnose firewall iprope lookup`, the
CLI form of the GUI's policy lookup), which `checks.yaml` runs for each
packet below, reports (all in on port2):

| packet                                 | device policy | asks                                          |
| -------------------------------------- | ------------- | --------------------------------------------- |
| tcp 192.0.2.130:9 -> 198.51.100.10:443 | 0             | source in the first object (`net_a`)          |
| tcp 192.0.2.100:9 -> 198.51.100.10:443 | 0             | source in the second object (`grp_b`)         |
| tcp 192.0.2.70:9 -> 198.51.100.10:443  | 1             | source in `net_b` but excluded from `grp_b`   |
| tcp 192.0.2.10:9 -> 198.51.100.10:443  | 1             | source in neither object                      |
| tcp 192.0.2.10:9 -> 198.51.100.30:22   | 0             | the negated TCP service itself                |
| udp 192.0.2.10:9 -> 198.51.100.30:22   | 2             | negated TCP service, UDP to the same port     |
| gre (47) 192.0.2.10 -> 198.51.100.30   | 2             | negated TCP service, a protocol with no ports |
| tcp 192.0.2.10:9 -> 198.51.100.50:8080 | 0             | VIP extip, the negated service                |
| tcp 192.0.2.10:9 -> 198.51.100.50:9090 | 3             | VIP extip, another service                    |
| tcp 192.0.2.10:9 -> 198.51.100.51:9090 | 0             | VIP mappedip, another service                 |
| tcp 192.0.2.10:9 -> 198.51.100.20:9090 | 0             | unrelated destination                         |

So a negated source of several objects matches a source in none of them,
an address group's excluded member counts as outside the group, a negated
TCP service matches UDP and GRE, and a policy whose destination is a VIP
matches the VIP's external address, not its mapped one, with the negated
service applied as for any other destination.

The answers come from the negation: with `srcaddr-negate` and both
`service-negate` lines unset on the running device, the first nine
packets got the opposite answer and the last two stayed at policy 0. With
them set again, port2 and port3 brought down and up, and the policies
moved into the order 2, 3, 1, the answers were those above.

`validation/filter_matches.json` records these verdicts for Batfish's
filter `zone~port2~to~zone~port3`, the one that holds the port2 to port3
policies. The lab test `test_filter_matches` asks Batfish's `testFilters`
for the same packets.

## What FortiOS refuses

FortiOS does not accept `set dstaddr-negate enable` on a policy whose
`dstaddr` is a VIP. On `next` it prints

```text
cannot negate vips.
object check operator error, -651, discard the setting
Command fail. Return code -651
```

and discards the policy. That is why policy 3 negates its service and not
its VIP destination.

## What Batfish does

Before batfish/batfish#10569 is fixed, Batfish reports each `*-negate`
line as "This syntax is unrecognized" and models the policy with the field
not negated, so it gives each of the first nine packets the opposite
verdict. It matches the VIP by its extip as the device does, so it agrees
on the last two.

## Notes

- The VM's evaluation license allows three firewall policies and does not
  let the VM forward traffic between the hosts, so the lab takes the
  device's verdicts from its policy lookup and sends no traffic. The hosts
  exist so that port2 and port3 are up.
- The policy lookup refuses ICMP on this FortiOS (`icmp` or protocol `1`
  gives `Command fail. Return code -16`), so GRE stands for a protocol
  other than TCP and UDP. The lookup takes it as protocol number 47, with
  ports 0.
- 198.51.100.20, .30, .50 and .51 are not hosts; they are in port3's
  connected subnet, which is all the policy lookup needs.
- The packets' source port is a single digit so that each lookup command,
  after the `fgt # ` prompt, fits in the terminal's 80 columns. A longer
  command is wrapped, and `lab_builder collect` then fails to collect its
  output.
- No routing protocol runs.
