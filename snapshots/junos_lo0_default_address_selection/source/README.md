# junos_lo0_default_address_selection

Whether vJunos-router 25.4R1.12 lists the unit `lo0.0` when the
configuration has nothing under `interfaces lo0`, and whether
`system default-address-selection` is what makes it appear. Batfish
creates neither `lo0` nor `lo0.0` for such a configuration
(batfish/lab-validation#359); this lab is the evidence a fix needs
(batfish/lab-validation#365).

    r1 ge-0/0/0 -- r2 ge-0/0/0   10.0.12.0/31, eBGP 64501 -- 64502

| Node | `system default-address-selection` | `interfaces lo0` | `routing-options router-id` |
| ---- | ---------------------------------- | ---------------- | --------------------------- |
| r1   | not set                            | none             | none                        |
| r2   | set                                | none             | none                        |

Each router exports its direct routes to the other. `checks.yaml`
verifies that the eBGP session is Established on both routers.

What to read: `show/<node>/show_interfaces_|_display_json.txt` for the
units of `lo0` and their address families, and
`show/<node>/show_bgp_neighbor_|_display_json.txt` for the local
address and local ID the router uses without a loopback.

The vJunos-switch half of batfish/lab-validation#365 (the same two
cases on vJunos-switch) is not part of this lab.

## Build

Built with `lab_builder` (see `infra/README.md`).
