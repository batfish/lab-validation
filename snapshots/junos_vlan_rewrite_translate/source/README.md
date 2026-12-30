# junos_vlan_rewrite_translate

What vJunos-router 25.4R1.12 does with `vlan-rewrite translate` on a
bridge trunk (batfish/batfish#6576): a frame that arrives on the trunk
tagged with the first VLAN is bridged in the second VLAN's bridge
domain, and a frame of that domain leaves the trunk tagged with the
first VLAN.

    r1 ge-0/0/0 -- r2 ge-0/0/0   r1: trunk VLAN 200, translate 100 200; r2: ge-0/0/0.100, tagged 100
    r1 ge-0/0/1 -- r2 ge-0/0/1   r1: trunk VLAN 300;                    r2: ge-0/0/1.300, tagged 300 (control)

r1 bridges two domains, `BD200` (VLAN 200, `irb.200` 10.0.200.1/24) and
`BD300` (VLAN 300, `irb.300` 10.0.30.1/24). Its ge-0/0/0 is

    unit 0 {
        family bridge {
            interface-mode trunk;
            vlan-id-list 200;
            vlan-rewrite {
                translate 100 200;
            }
        }
    }

r2 is a plain router with a tagged subinterface on each link
(ge-0/0/0.100 10.0.200.2/24 and ge-0/0/1.300 10.0.30.2/24). r1 (AS 65001)
and r2 (AS 65002) run an eBGP session over each link. r2 advertises
192.0.2.100/32 only to 10.0.200.1 and 192.0.2.30/32 only to 10.0.30.1. r2
tags the first link with VLAN 100, which r1's trunk does not carry, so
the session over it comes up only if r1 translates VLAN 100 to 200.

On the device both sessions are Established and r1 has 192.0.2.100/32
via 10.0.200.2 and 192.0.2.30/32 via 10.0.30.2, by BGP. With the
`vlan-rewrite` statement deactivated, the VLAN 100 session does not come
up and r1 has no route to 192.0.2.100/32, while the control is unchanged.

The issue is about an EX switch, which writes the same statement under
`family ethernet-switching`. vJunos-router ignores `family
ethernet-switching` on an interface ("configuration block ignored:
unsupported platform"), so this lab uses the MX form, `family bridge`
and `bridge-domains`. On this platform `vlan-rewrite` is accepted only
on a trunk with `vlan-id-list`, so both of r1's ports are trunks.

What this lab shows Batfish missing:

- `vlan-rewrite translate 100 200` is reported as unrecognized syntax
  (`validation/parse_warnings.yaml`, test_recognized_lines on r1).
- The VLAN 100 session and 192.0.2.100/32 on r1. Batfish would also need
  `family bridge vlan-id-list` (batfish/batfish#10759) for this session,
  as it does for the VLAN 300 control.

`checks.yaml` checks that both sessions are Established and that r1 has
each prefix with the next hop of its VLAN. No session stays down by
design.

What to read: `show/r1/show_route_|_display_json.txt` (192.0.2.100/32
and 192.0.2.30/32, each via BGP) and
`show/r1/show_bgp_neighbor_|_display_json.txt`.

## Build

Built with `lab_builder` (see `infra/README.md`).
