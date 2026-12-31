# junos_destination_address_excluded: a security policy's `destination-address-excluded`

One vSRX (containerlab `juniper_vsrx`, Junos 21.3R1.9) between three FRR
hosts. Its only security policy is the global policy `p1`, the construct
of batfish/batfish#1237:

```text
set security address-book global address h2-net 10.0.2.0/24
set security policies global policy p1 match source-address any
set security policies global policy p1 match destination-address h2-net
set security policies global policy p1 match destination-address-excluded
set security policies global policy p1 match application any
set security policies global policy p1 then permit
set security policies default-policy deny-all
```

```text
  h1 eth1 10.0.1.2 --- ge-0/0/0 10.0.1.1 (trust)
                                          fw
  h2 eth1 10.0.2.2 --- ge-0/0/1 10.0.2.1 (untrust)
  h3 eth1 10.0.3.2 --- ge-0/0/2 10.0.3.1 (untrust)
```

No routing protocol runs; each host has a static default route to fw.

## What the device does

`destination-address-excluded` negates the policy's destination-address
match: `p1` matches every destination except the addresses of `h2-net`.
A packet to 10.0.2.0/24 does not match `p1` and meets the default policy,
`deny-all`; a packet to any other destination matches `p1` and is
permitted. `show security policies detail` lists the match as
`Destination addresses(excluded): h2-net(global): 10.0.2.0/24`.

The SRX's own policy lookup, `show security match-policies global ...`,
which `checks.yaml` runs for each packet below (and which is collected under
`show/fw/`), reports:

| packet (tcp, sport 40000, dport 80) | zones              | device policy    | verdict |
| ----------------------------------- | ------------------ | ---------------- | ------- |
| 10.0.1.2 -> 10.0.3.2                | trust -> untrust   | `p1`             | permit  |
| 10.0.1.2 -> 10.0.2.2                | trust -> untrust   | `Default-Policy` | deny    |
| 10.0.2.2 -> 10.0.1.2                | untrust -> trust   | `p1`             | permit  |
| 10.0.3.2 -> 10.0.2.2                | untrust -> untrust | `Default-Policy` | deny    |

The third row shows that the exclusion is on the destination only: h2-net as
the source is still matched by `source-address any`. Traffic agrees: from
h1, a ping to h3 is answered and a ping to h2 is not (both collected under
`show/h1/`), and `show security flow session` lists the h1 to h3 session
under policy `p1`.

`validation/filter_matches.json` records these verdicts for Batfish's
filter `~SECURITY_POLICIES_TO~<egress interface>`, which holds the zone and
global policies and the default policy for traffic leaving that interface,
with each packet entering on its ingress interface. The lab test
`test_filter_matches` asks Batfish's `testFilters` for the same packets.

## What Batfish does

Before batfish/batfish#1237 is fixed, Batfish warns that
`destination-address-excluded` is not supported and ignores it, so it reads
`p1` as matching only 10.0.2.0/24: it permits the packets to h2 and denies
the others by the default policy, the opposite of the device for each of
the four packets.

## Notes

- Without the `global` keyword, `show security match-policies` ignores the
  global policies and answers `Default-Policy` for every packet, though the
  device's traffic does meet `p1`. The checks therefore set `global: true`.
- Interfaces are in security zones that allow inbound ping; there are no
  zone-pair policies, so the global policy and the default policy decide
  all transit traffic, intra-zone traffic included.
