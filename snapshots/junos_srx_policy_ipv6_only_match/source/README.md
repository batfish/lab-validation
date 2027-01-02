# junos_srx_policy_ipv6_only_match: security policies that match only IPv6

One vSRX (containerlab `juniper_vsrx`, Junos 21.3R1.9) between two FRR
hosts, for batfish/batfish#11015. Zone A to B has a policy that matches
`source-address any-ipv6`, and zone B to A one that matches `application
junos-icmp6-all`. The device applies neither to IPv4 traffic; Batfish,
before the fix, permits IPv4 traffic by both.

The policies are the issue's P and Q, each followed by one that permits
SSH:

```text
set security policies from-zone A to-zone B policy P match source-address any-ipv6
set security policies from-zone A to-zone B policy P match destination-address any
set security policies from-zone A to-zone B policy P match application any
set security policies from-zone A to-zone B policy P then permit
set security policies from-zone A to-zone B policy SSH-A-B match source-address any
set security policies from-zone A to-zone B policy SSH-A-B match destination-address any
set security policies from-zone A to-zone B policy SSH-A-B match application junos-ssh
set security policies from-zone A to-zone B policy SSH-A-B then permit
set security policies from-zone B to-zone A policy Q match source-address any
set security policies from-zone B to-zone A policy Q match destination-address any
set security policies from-zone B to-zone A policy Q match application junos-icmp6-all
set security policies from-zone B to-zone A policy Q then permit
set security policies from-zone B to-zone A policy SSH-B-A match source-address any
set security policies from-zone B to-zone A policy SSH-B-A match destination-address any
set security policies from-zone B to-zone A policy SSH-B-A match application junos-ssh
set security policies from-zone B to-zone A policy SSH-B-A then permit
set security policies default-policy deny-all
```

```text
  h1 eth1 10.0.1.2 --- ge-0/0/0 10.0.1.1 (zone A)
                                          fw
  h2 eth1 10.0.2.2 --- ge-0/0/1 10.0.2.1 (zone B)
```

No routing protocol runs; each host has a static default route to fw. The
hosts have no IPv6 addresses: a vSRX drops IPv6 transit traffic until
`security forwarding-options family inet6 mode flow-based` is set, which
takes a reboot, so P and Q are shown to be in force for IPv6 by the SRX's
policy lookup alone.

## What the device does

`any-ipv6` is the address that matches every IPv6 address and no IPv4
address, and `junos-icmp6-all` is the application of ICMPv6 (IP protocol
58), which no IPv4 packet has. So P and Q match no IPv4 packet at all. An
IPv4 packet from A to B passes P by and an IPv4 packet from B to A passes Q
by; unless it is SSH, it meets the default policy, `deny-all`.

The SRX's own policy lookup, `show security match-policies ...`, which
`checks.yaml` runs for each packet below (and which is collected under
`show/fw/`), reports:

| packet                                         | zones  | device policy    | verdict |
| ---------------------------------------------- | ------ | ---------------- | ------- |
| 10.0.1.2 -> 10.0.2.2 tcp 40000 -> 80           | A -> B | `Default-Policy` | deny    |
| 10.0.1.2 -> 10.0.2.2 tcp 40000 -> 22           | A -> B | `SSH-A-B`        | permit  |
| 2001:db8:1::2 -> 2001:db8:2::2 tcp 40000 -> 80 | A -> B | `P`              | permit  |
| 10.0.2.2 -> 10.0.1.2 tcp 40000 -> 80           | B -> A | `Default-Policy` | deny    |
| 10.0.2.2 -> 10.0.1.2 tcp 40000 -> 22           | B -> A | `SSH-B-A`        | permit  |
| 10.0.2.2 -> 10.0.1.2 icmp                      | B -> A | `Default-Policy` | deny    |
| 2001:db8:2::2 -> 2001:db8:1::2 protocol 58     | B -> A | `Q`              | permit  |

(The lookup requires a source and destination port for every protocol,
ICMP included; the ICMP rows give 1 and 1.)

Traffic agrees. The hosts listen for SSH: a TCP connect from either host
to port 22 of the other opens, while one to port 80 times out and a ping
gets no answer, in both directions. All are collected under `show/h1/` and
`show/h2/`.

`validation/filter_matches.json` records the IPv4 verdicts for Batfish's
filter `~SECURITY_POLICIES_TO~<egress interface>`, which holds the zone
policies and the default policy for traffic leaving that interface, with
each packet entering on its ingress interface: TCP 80 and an ICMP echo
request are denied in both directions, TCP 22 is permitted. The lab test
`test_filter_matches` asks Batfish's `testFilters` for the same packets.
`show/connectivity.yaml` records the host-to-host probes for
`test_connectivity_matrix`. The IPv6 lookups are not compared: Batfish's
`testFilters` takes only IPv4 packets.

## What Batfish does

Before batfish/batfish#11015 is fixed, Batfish converts a security policy
term whose only restriction is a match that holds only for IPv6
(`source-address any-ipv6`, `application junos-icmp6-all`) with that match
left out, so it reads P and Q as matching every packet. `testFilters`
permits each IPv4 packet that the device denies, TCP 80 and the ICMP echo
request in both directions, at the line `Match security policy from zone A
to zone B` (or `B to A`), and its traceroute accepts the same four probes
from the hosts. It agrees with the device on the SSH packets.
`validation/sickbay.yaml` lists these failures of `test_filter_matches` and
`test_connectivity_matrix`.
