# junos_apply_groups_host_name

What vJunos-router 25.4R1.12 takes as its host-name when `system host-name`
is set in configuration groups (batfish/batfish#6411). Junos documents that
the groups an `apply-groups` statement lists are in priority order: "The
configuration data in the first group takes priority over the data in
subsequent groups", and a statement configured outside any group overrides
every group.

    r1 ge-0/0/0 -- r2 ge-0/0/0   10.0.12.0/31   no routing protocol

| Node | Top-level `system host-name` | Groups (in the order defined)  | `apply-groups`  | Host-name on the device   |
| ---- | ---------------------------- | ------------------------------ | --------------- | ------------------------- |
| r1   | none                         | `HN_A`: `r1-a`, `HN_B`: `r1`   | `[ HN_B HN_A ]` | `r1`, from `HN_B`         |
| r2   | `r2`                         | `HN_A`: `r2-a`, `HN_B`: `r2-b` | `[ HN_B HN_A ]` | `r2`, the top-level value |

On r1 the group that wins is listed first in `apply-groups` but defined
second and second in alphabetical order, so taking the last group listed,
the first group defined or the first in name order gives `r1-a`. r2 is the control: its own host-name wins
over both groups.

The vJunos image's base configuration sets `system host-name` to the node's
name. r1's startup config removes it with `delete: host-name;`, so r1's
collected configuration has `host-name` only under its groups.

Each node's name in this lab is the host-name the device took, so a model
that derives another host-name from a configuration has no node of that
name: `test_configuration_format` fails for it, and so does every other
test of the node.

What to read: `configs/<node>/show_configuration_|_display_set.txt` for the
groups and `apply-groups`, and `host-name` in
`show/<node>/show_version_|_display_json.txt` for the host-name the device
took.

The lab runs no routing protocol. `checks.yaml` checks that the r1--r2
link is up on both ends.

## Build

Built with `lab_builder` (see `infra/README.md`).
