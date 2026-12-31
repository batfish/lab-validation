# junos_irb_unit_mtu

What vJunos-router 25.4R1.12 gives as the protocol (inet) MTU of an `irb`
unit with no `mtu` configured, by the ports of the bridge domain the unit
is the `routing-interface` of (batfish/batfish#10798). r1's bridge domains
each have a port; r2's have none.

    r1 ge-0/0/0 -- r2 ge-0/0/0
    r1 ge-0/0/1 -- r2 ge-0/0/1
    r1 ge-0/0/2 -- r2 ge-0/0/2
    r1 ge-0/0/4 -- r2 ge-0/0/4
    r1 ge-0/0/5 -- r2 ge-0/0/5

| unit       | bridge domain and its ports                                 | inet MTU |
| ---------- | ----------------------------------------------------------- | -------- |
| r1 irb.100 | BD100: ge-0/0/0, trunk, no `mtu`                            | 1500     |
| r1 irb.300 | BD300: ge-0/0/1, access, no `mtu`                           | 1500     |
| r1 irb.400 | BD400: ge-0/0/2, trunk, `mtu 9192`                          | 9178     |
| r1 irb.700 | BD700: ge-0/0/4 access `mtu 9192`, ge-0/0/5 access no `mtu` | 1500     |
| r2 irb.200 | BD200: no port                                              | 1514     |
| r2 irb.600 | BD600: no port; irb.600 has `family inet mtu 1400`          | 1400     |

The device gives an irb unit with no `mtu` of its own the smallest
protocol MTU of the ports in its bridge domain: a port's media MTU less the
14-byte Ethernet header, 1500 for a port with no `mtu` and 9178 for one
with `mtu 9192`. An irb unit whose bridge domain has no port gets 1514, the
irb's own media MTU, without the 14 bytes taken off; so does one in no
bridge domain at all. A `family inet mtu` on the unit is used as it is.
What counts is the ports configured in the bridge domain, not whether they
are up: with its only port disabled, an irb unit keeps 1500.

Batfish gives every irb unit with no `mtu` 1500, so r1's irb.400 and r2's
irb.200 differ from the device (batfish/batfish#10798).

r2's irb.200 and irb.600 are down on the device, since their bridge
domains have no port, and their addresses get only a `Local` route with
next hop `Reject`. Batfish keeps them active, with a connected route on
the irb. That is a second difference (batfish/batfish#10869), and it is kept on r2 so that r1's
`test_interface_properties` fails for the MTU alone.

The ports are in bridge domains with `family bridge`, which is what
vJunos-router (an MX) supports. It ignores `family ethernet-switching` and
`vlans ... l3-interface` ("unsupported platform"), and with those its irb
units are in no bridge domain and all get 1514.

r2's ports are the far ends of r1's, so that r1's ports are up; they are
routed ports with no `mtu`. No routing session runs in this lab. r2's
irb.200 and irb.600 are down by design; `checks.yaml` checks that r1's irb
units and every linked port on both routers are up.

What to read: `show/<node>/show_interfaces_|_display_json.txt`, the `mtu` of
the `inet` `address-family` of each irb `logical-interface`. The lab's
`test_interface_properties` compares it with Batfish's `MTU` of the same
unit.

Not shown here: vJunos-switch (a QFX), on which batfish/batfish#10798
was seen with `vlans` and `l3-interface`, and `mtu` set on `interfaces
irb` itself.

## Build

Built with `lab_builder` (see `infra/README.md`).
