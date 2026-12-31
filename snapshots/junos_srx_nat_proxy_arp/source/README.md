# junos_srx_nat_proxy_arp

What vSRX 21.3R1.9 does with `security nat proxy-arp` for static NAT
addresses on its outside subnet (batfish/batfish#10685). An SRX answers
ARP for a NAT address in the ingress interface's subnet only when
`security nat proxy-arp` lists it. A router on that subnet then hands the
SRX the traffic for the address, and the SRX translates it and applies its
security policies.

```text
             198.51.100.0/28                       10.20.0.0/24
  edge ge-0/0/0 .1 ------ .2 ge-0/0/0  srx  ge-0/0/1 .1 ------ web .10 .11 .12
  (vJunos-router)          zone untrust     zone dmz           (Linux host)
```

srx publishes three inside addresses by static NAT (rule-set `rs-in`,
from zone `untrust`):

| outside       | inside     | proxy ARP | untrust to dmz policy          |
| ------------- | ---------- | --------- | ------------------------------ |
| 198.51.100.10 | 10.20.0.10 | yes       | `ping-in`: permit ping, count  |
| 198.51.100.11 | 10.20.0.11 | yes       | `deny-web-02`: deny all, count |
| 198.51.100.12 | 10.20.0.12 | no        | `ping-in`: permit ping, count  |

    set security nat proxy-arp interface ge-0/0/0.0 address 198.51.100.10/32
    set security nat proxy-arp interface ge-0/0/0.0 address 198.51.100.11/32

edge has only its address on the subnet: it reaches each NAT address by
ARP. `web` is a Linux node holding the three inside addresses, with srx
as its default gateway. It has no configuration in the snapshot; Batfish
does not model it, and the snapshot has no layer-1 edge to it. No device
runs a routing protocol.

## What the devices do

- edge resolves 198.51.100.10 and 198.51.100.11 to the MAC address it has
  for srx's own 198.51.100.2, and has no entry for 198.51.100.12
  (`show/edge/show_arp_no-resolve_|_display_json.txt`).
- edge's ping to 198.51.100.10 is answered
  (`show/edge/ping_198.51.100.10_count_3_rapid.txt`): srx translates it to
  10.20.0.10 (rule `web-01`'s translation hits and successful sessions in
  `show/srx/show_security_nat_static_rule_all.txt`) and `ping-in` permits
  it (`show/srx/show_security_policies_hit-count.txt`).
- edge's ping to 198.51.100.11 gets no answer
  (`show/edge/ping_198.51.100.11_count_3_rapid.txt`): srx translates it
  (rule `web-02`'s translation hits, with no successful session) and
  `deny-web-02` denies it (its hit count).
- edge's ping to 198.51.100.12 gets no answer
  (`show/edge/ping_198.51.100.12_count_3_rapid.txt`), though `ping-in`
  would permit it: srx does not answer ARP for the address, and rule
  `web-03` has no translation hit.
- edge's ping to srx's own 198.51.100.2 is answered, so the link works.

`show/connectivity.yaml` records edge's pings to 198.51.100.2, .10 and
.11. Batfish's traceroute for each is compared by
`test_connectivity_matrix`. The ping to .11 tells whether Batfish hands
the traffic to srx: if it does, srx denies it; if no node owns the
address, the trace ends delivered to the subnet on edge. The ping to .12
is not in the matrix: no device answers for it, and Batfish models an
unanswered address in a connected subnet as delivered to the subnet.

`checks.yaml` checks that the three ports are up, that srx has the two
proxy ARP entries and none for .12, the four pings from edge, edge's ARP
entries, the hit counts of both policies, and the translation hits of the
three static NAT rules. Its `collect` list records edge's pings and srx's
static NAT rules and policy hit counts.

The subnets are not in 10.0.0.0/24 because vrnetlab puts each vJunos and
vSRX node's management interface (fxp0) in that subnet.

## Build

Built with `lab_builder` (see `infra/README.md`).
