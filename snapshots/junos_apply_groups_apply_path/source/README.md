# junos_apply_groups_apply_path

What vJunos-router 25.4R1.12 puts in an `apply-path` prefix-list when the
statements it reads, or the `apply-path` itself, are set in configuration
groups as well as in the main configuration (batfish/batfish#10779).
Junos documents that "values specified at the specific hierarchy level
override values inherited from the configuration group" and that "the
configuration data in the first group takes priority over the data in
subsequent groups". A single-valued statement, such as a BGP group's
`local-address` or a prefix-list's `apply-path`, therefore has one value,
and the prefix-list holds only what that value gives.

    dut ge-0/0/0 -- peer ge-0/0/0   10.0.12.0/31
    dut ge-0/0/1 -- peer ge-0/0/1   192.0.2.0/31
    iBGP AS 65000, two sessions between loopbacks (statics over ge-0/0/0):
      group A   dut 10.0.0.2 -- peer 10.0.0.9   dut exports prefix-list LOCAL
      group B   dut 10.0.1.1 -- peer 10.0.1.9   dut exports prefix-list ADDRS

dut has `apply-groups [ G1 G2 ]` and these values:

| Statement                      | Main configuration   | G1                   | G2       | In effect            |
| ------------------------------ | -------------------- | -------------------- | -------- | -------------------- |
| `bgp group A local-address`    | 10.0.0.2             | 10.0.0.1             |          | 10.0.0.2 (main)      |
| `bgp group B local-address`    |                      | 10.0.1.1             | 10.0.1.2 | 10.0.1.1 (G1, first) |
| `prefix-list ADDRS apply-path` | `ge-0/0/0` addresses | `ge-0/0/1` addresses |          | `ge-0/0/0` (main)    |

`prefix-list LOCAL` is `apply-path "protocols bgp group <*> local-address <*>"`.
All four local-address values are lo0 addresses of dut, so each is a direct
route dut could export. Group A exports the direct routes that match LOCAL,
group B those that match ADDRS (`from protocol direct; prefix-list ...`,
then reject).

The device:

- brings up both sessions. peer accepts them only from 10.0.0.2 and
  10.0.1.1, so these are the local-addresses dut uses;
- advertises 10.0.0.2/32 and 10.0.1.1/32 to 10.0.0.9. LOCAL holds the two
  values in effect, not 10.0.0.1 or 10.0.1.2;
- advertises 10.0.12.0/31 only to 10.0.1.9. ADDRS is the main
  configuration's `ge-0/0/0` apply-path, not G1's `ge-0/0/1` one, so
  192.0.2.0/31 is not advertised.

A model that keeps every group's value has LOCAL with all four lo0
addresses and ADDRS with 192.0.2.0/31 as well. peer then gets 10.0.0.1/32,
10.0.1.2/32 and 192.0.2.0/31 over BGP, which the device's peer does not
have.

peer has static routes to 10.0.0.2/32 and 10.0.1.1/32, so the BGP routes
for those prefixes, and for 10.0.12.0/31 (Direct on peer), are in peer's
BGP RIB but are not active.

What to read: dut's `show_configuration_|_display_inheritance_|_display_set.txt`
(the values in effect), dut's `show_route_advertising-protocol_bgp_*` files
(what each session sends), and peer's `show_route_protocol_bgp_detail_|_display_json.txt`.

`checks.yaml` checks that ge-0/0/1 is up on both ends, that all four
session ends are Established, and that peer has 10.0.0.2/32, 10.0.1.1/32
and a BGP route for 10.0.12.0/31.

## Build

Built with `lab_builder` (see `infra/README.md`).
