# junos_bgp_export_active_route

Which route vJunos-router 25.4R1.12 advertises to an eBGP neighbor for a
prefix that has both an active non-BGP route and an inactive BGP route, with
and without `advertise-inactive` (batfish/batfish#7611). r1 runs the vendor
NOS; s1-s3 are FRR 10.7.1. See `topology.clab.yml` for the links.

| Node | AS    | Role                                                    |
| ---- | ----- | ------------------------------------------------------- |
| r1   | 64500 | router under test                                       |
| s1   | 64501 | sends 192.0.2.0/26, 192.0.2.64/26, 192.0.2.128/26 to r1 |
| s2   | 64502 | receiver; r1's group to it sets `advertise-inactive`    |
| s3   | 64503 | receiver; r1's group to it has no `advertise-inactive`  |

r1 has static discard routes for 192.0.2.0/26 and 192.0.2.64/26, which are
active over the BGP paths from s1 (preference 5 against 170).
192.0.2.128/26 has only the BGP path. r1 exports to s2 and s3 with the
same policy, `TO-PEERS`.

| Prefix         | r1's routes                     | `TO-PEERS` accepts | s2 receives (advertise-inactive) | s3 receives   |
| -------------- | ------------------------------- | ------------------ | -------------------------------- | ------------- |
| 192.0.2.0/26   | static (active), BGP (inactive) | static and BGP     | `64500` only (the static route)  | `64500` only  |
| 192.0.2.64/26  | static (active), BGP (inactive) | BGP only           | `64500 64501` (the BGP route)    | nothing       |
| 192.0.2.128/26 | BGP (active)                    | BGP                | `64500 64501`                    | `64500 64501` |

The device sends each neighbor at most one route per prefix. When the policy
accepts the active route, that is the route it sends, and `advertise-inactive`
does not add the inactive BGP route. `advertise-inactive` sends the inactive
BGP route only when the policy rejects the active route (192.0.2.64/26).
Without `advertise-inactive`, 192.0.2.64/26 is not sent to s3 at all. That
route stays absent by design, so `checks.yaml` has no check for it.

`checks.yaml` checks r1's three sessions and the route each receiver must
have.

Sickbay:

- s2 BGP RIB: Batfish sends s2 the inactive BGP route for 192.0.2.0/26
  (`64500 64501`) where the device sends the active static route (`64500`),
  batfish/batfish#7611.

## Build

Built with `lab_builder` on an EC2 host (see `infra/README.md`).
