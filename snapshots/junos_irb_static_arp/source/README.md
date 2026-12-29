# junos_irb_static_arp

What vJunos-router 25.4R1.12 does with a static ARP entry on an IRB
interface (batfish/batfish#6185). The entry must name the layer-2
interface the neighbor is reached through (`l2-interface`): without it,
Junos refuses the configuration at commit ("Static arp on an irb
interface needs to specify l2-interface"). With it, the entry is
installed and the two IRBs reach each other.

    r1 ge-0/0/0 -- r2 ge-0/0/0   VLAN 10

Each router has bridge domain `BD10` (VLAN 10) with one access port,
ge-0/0/0, and `irb.10` as its routing interface. The IRBs are a /31,
r1 10.0.0.0 and r2 10.0.0.1, and each has a fixed MAC address
(`interfaces irb unit 10 mac`): r1 00:00:5e:00:53:01, r2
00:00:5e:00:53:02. Each router has a static ARP entry for the other's
IRB address:

    r1: address 10.0.0.0/31 { arp 10.0.0.1 l2-interface ge-0/0/0.0 mac 00:00:5e:00:53:02; }
    r2: address 10.0.0.1/31 { arp 10.0.0.0 l2-interface ge-0/0/0.0 mac 00:00:5e:00:53:01; }

r1 (AS 65001) and r2 (AS 65002) run eBGP between the IRB addresses, and
each advertises its loopback (192.0.2.1/32, 192.0.2.2/32).

On the device:

- `show arp no-resolve` lists the static entry as `irb.10 [ge-0/0/0.0]`
  with flag `permanent`, the MAC address of the configuration.
- The session is Established and each router has the other's loopback
  by BGP via the IRB.
- `show configuration | display set` prints each entry as two lines,
  one with `l2-interface` and one with `mac`:

      set interfaces irb unit 10 family inet address 10.0.0.0/31 arp 10.0.0.1 l2-interface ge-0/0/0.0
      set interfaces irb unit 10 family inet address 10.0.0.0/31 arp 10.0.0.1 mac 00:00:5e:00:53:02

  This is the configuration the snapshot holds
  (`configs/r1/show_configuration_|_display_set.txt`).

`checks.yaml` checks that both IRBs are up, that the session is
Established on both ends, that each router has the other's loopback,
and that r1 refuses its own entry once its `l2-interface` is deleted
(a `commit check` that is rolled back).

What to read: `configs/<node>/show_configuration_|_display_set.txt` for the two
lines of each entry; `show/<node>/show_route_|_display_json.txt` and
`show/<node>/show_route_protocol_bgp_detail_|_display_json.txt` for the
routes over the IRB session.

## Build

Built with `lab_builder` (see `infra/README.md`).
