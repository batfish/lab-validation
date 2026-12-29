# junos_interface_range_wildcard

Which interfaces vJunos-router 25.4R1.12 places in an `interface-range`
whose `member` has `*` in a position, such as `member ge-*/0/*`, and in
one whose bracket member runs past the device's last port. Batfish
parses a `*` member, warns "Use of '*' as fpc or pic or port is not
currently supported", and applies none of that member's settings
(batfish/batfish#4849). Bracket members it expands to every name they
list.

    r1 ge-0/0/0 -- r2 ge-0/0/0   10.1.0.0/24
    r1 ge-0/0/1 -- r2 ge-0/0/1   10.1.1.0/24
    r1 ge-0/0/2 -- r2 ge-0/0/2   10.1.2.0/24
    r1 ge-0/0/3 -- r2 ge-0/0/3   10.1.3.0/24

The device has twelve ports, `ge-0/0/0` to `ge-0/0/11`; the four links
use the first four. Each link end has an address in its own interface
stanza.

## Cases

r1:

    interface-range ALL   member "ge-*/0/*"   description from-range, mtu 2000
    interface-range NONE  member "xe-*/0/*"   description no-such-type
    ge-0/0/2              description own
    ge-5/0/0              unit 0 family inet address 10.5.0.1/24 (no hardware)

r2:

    interface-range FPC   member "ge-*/0/1"        description fpc-wildcard, mtu 2000
    interface-range LONG  member "ge-0/0/[3-47]"   description long-range, mtu 3000

Every line commits, with no warning.

## What the device does

| Node | Port(s)                  | Description    | MTU  |
| ---- | ------------------------ | -------------- | ---- |
| r1   | ge-0/0/0, 1, 3           | `from-range`   | 2000 |
| r1   | ge-0/0/2                 | `own`          | 2000 |
| r1   | ge-0/0/4 to 11 (no link) | `from-range`   | 2000 |
| r2   | ge-0/0/0, ge-0/0/2       | none           | 1514 |
| r2   | ge-0/0/1                 | `fpc-wildcard` | 2000 |
| r2   | ge-0/0/3 to 11           | `long-range`   | 3000 |

- `*` covers the platform's name space, not only the ports the device has
  or the interfaces the configuration names. On r1, `display inheritance`
  (`show configuration interfaces | display inheritance | display set`)
  lists `description from-range` and `mtu 2000` for every `ge-F/0/P` with
  F from 0 to 11 and P from 0 to 127 (1536 names, less `ge-0/0/2`'s
  description), and `show interfaces descriptions` lists them all.
  `show interfaces` lists only the twelve real ports, every one of them
  with the range's description and MTU, linked or not.
- `ge-5/0/0`, configured with no hardware behind it, inherits the range
  too (`display inheritance`); it is not in `show interfaces`, and the
  device installs no route for its address, 10.5.0.1/24. Batfish
  installs the connected and local routes (batfish/batfish#10732).
- An interface's own `description` wins over the range's (`ge-0/0/2`);
  the range's `mtu` still applies to it.
- `*` stays within the member's type: `fxp0` and the other non-`ge`
  interfaces get nothing from ALL. NONE (`xe-*/0/*`) commits although
  the device has no `xe-` port; `display inheritance` lists
  `xe-F/0/P description no-such-type` for the same 1536 positions, and
  no real interface gets it.
- `*` in the FPC position alone (r2 FPC, `ge-*/0/1`) matches: the
  inheritance lists `ge-0/0/1` to `ge-11/0/1`, and the one that exists,
  `ge-0/0/1`, gets the range's description and MTU.
- The bracket member of LONG puts `ge-0/0/3` to `ge-0/0/47` in the
  inherited configuration. Only `ge-0/0/3` to `ge-0/0/11` exist and
  appear in `show interfaces`.

What to read: `show/<node>/show_interfaces_|_display_json.txt`, where
each `physical-interface` has `description` and `mtu`. The
`display inheritance` and `show interfaces descriptions` results above
were read from the running devices and are not among the lab's files.
The lab's test, `test_interface_properties`, compares the description of
each physical port other than management with Batfish's `Description`.
It does not compare MTU: Junos reports a port's MTU with the Ethernet
header (1514 by default) and the validator leaves MTU out for every
Junos lab.

No routing session runs in this lab. `checks.yaml` checks that the four
links are up on both routers.

## Build

Built with `lab_builder` (see `infra/README.md`).
