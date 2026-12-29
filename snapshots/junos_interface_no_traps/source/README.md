# junos_interface_no_traps

What vJunos-router 25.4R1.12 does with `no-traps` under `interfaces`: it
stops sending SNMP link up/down traps for the interface the statement is
on, and only that one. Batfish parses the statement and ignores it, and
its `interfaceProperties` question has no property for SNMP traps, so
nobody can check the setting with Batfish (batfish/batfish#5686).

    r1 ge-0/0/0 -- r2 ge-0/0/0
    r1 ge-0/0/1 -- r2 ge-0/0/1
    r1 ge-0/0/2 -- r2 ge-0/0/2

| r1 interface | Config                     | SNMP-Traps flag | `ifLinkUpDownTrapEnable` |
| ------------ | -------------------------- | --------------- | ------------------------ |
| ge-0/0/0     | `no-traps` on the port     | absent          | disabled(2)              |
| ge-0/0/0.0   | (none on the unit)         | present         | enabled(1)               |
| ge-0/0/1     | (none on the port)         | present         | enabled(1)               |
| ge-0/0/1.0   | `no-traps` on unit 0       | absent          | disabled(2)              |
| ge-0/0/2     | no trap statement, control | present         | enabled(1)               |
| ge-0/0/2.0   | no trap statement, control | present         | enabled(1)               |

The two places do not inherit from each other: `no-traps` on the port
leaves traps on for its unit, and `no-traps` on a unit leaves them on
for its port. r2 has no trap statement; it is only the far end of r1's
links, so that they are up.

What to read: `show/r1/show_interfaces_|_display_json.txt`. Junos lists
`iff-snmp-traps` among the `if-config-flags` of each physical and logical
interface that sends link traps (`Interface flags: SNMP-Traps` in the
text form of `show interfaces`). The lab's `test_interface_properties`
compares that with Batfish's value for the interface, and reports each
interface the device sends no traps for while Batfish does not say so.
The `ifLinkUpDownTrapEnable` column above is from `show snmp mib walk
ifLinkUpDownTrapEnable` (IF-MIB), which agrees with the flag; it is not
collected.

The setting does not depend on the link: the flags stayed as above with
r1's ports administratively down and after they came back up. No SNMP
manager is configured, so the device sends no trap anywhere; the flag
and the MIB object are its own report of what it would send.

No routing session runs in this lab. `checks.yaml` checks that r1's
three units are up.

## Build

Built with `lab_builder` (see `infra/README.md`).
