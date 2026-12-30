# junos_bmp_apply_groups

What vJunos-router 25.4R1.12 does with `apply-groups` placed directly under
`routing-options bmp`, and with an `apply-path` prefix-list over the BMP
stations' addresses (batfish/batfish#10781). Junos allows `apply-groups` at
every hierarchy level.

    r1 ge-0/0/0 -- r2 ge-0/0/0   10.0.12.0/31   eBGP 64501 -- 64502

r1's BMP configuration:

| Station | Where it is configured                                         | Address    |
| ------- | -------------------------------------------------------------- | ---------- |
| S1      | group `BMP`, applied by `routing-options bmp apply-groups BMP` | 192.0.2.10 |
| S2      | `routing-options bmp`, outside any group                       | 192.0.2.20 |

r1 also has `prefix-list BMP-STATIONS apply-path "routing-options bmp station
<*> station-address <*>"`, three discard static routes (192.0.2.10/32,
192.0.2.20/32, 192.0.2.30/32), and an export policy toward r2 that accepts the
static routes BMP-STATIONS matches and rejects everything else.

What the device does: r1 inherits station S1 from the group, and the
apply-path expands to both 192.0.2.10/32 and 192.0.2.20/32. r1 exports those
two routes to r2, and not 192.0.2.30/32. So r2's RIB has 192.0.2.10/32 and
192.0.2.20/32 from r1. S2 is the control: its address is in the prefix-list
without any group. 192.0.2.30/32 is the control for the policy's reject.

A model that does not apply the group at `routing-options bmp` has no station
S1, leaves 192.0.2.10/32 out of BMP-STATIONS, and does not predict that route
on r2: `test_main_rib_routes` and `test_bgp_rib_routes` fail for r2.
`validation/parse_warnings.yaml` also asks that Batfish recognize the
`apply-groups` line (`test_recognized_lines`).

Junos refuses a BMP station without `connection-mode` ("Invalid BMP config"),
so each station has `connection-mode active`. No station is reachable (each
address is a discard route), so r1's BMP sessions never come up; the lab does
not depend on them and has no check for them.

What to read on r1:
`configs/r1/show_configuration_|_display_set.txt` for the group and the
`apply-groups` line;
`show/r1/show_configuration_routing-options_bmp_|_display_inheritance.txt`
for the stations r1 has after inheritance;
`show/r1/show_configuration_policy-options_prefix-list_BMP-STATIONS_|_display_inheritance.txt`
for what the apply-path expanded to; and
`show/r1/show_route_advertising-protocol_bgp_10.0.12.1_|_display_json.txt`
for what r1 sends r2. On r2, `show/r2/show_route_|_display_json.txt`.

`checks.yaml` checks the BGP session on both ends, that r2 has 192.0.2.10/32
and 192.0.2.20/32 and not 192.0.2.30/32, and r1's apply-path expansion.

## Build

Built with `lab_builder` (see `infra/README.md`).
