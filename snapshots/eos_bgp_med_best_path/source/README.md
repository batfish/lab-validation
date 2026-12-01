# eos_bgp_med_best_path

Where and when Arista cEOS 4.36.0.1F compares the MED in BGP best-path selection,
the same cases as `frr_bgp_med_best_path` plus `always-compare-med` and
confederations. The routers under test run the vendor NOS; s2-s6 are FRR
10.7.1 route senders. See `topology.clab.yml` for the links.

| Node   | AS                          | Role                                                             |
| ------ | --------------------------- | ---------------------------------------------------------------- |
| r1     | 64500                       | MED before eBGP over iBGP, and two controls                      |
| r5     | 64500                       | MED only within a neighbor AS                                    |
| r6     | 64500                       | guard: lower-MED iBGP path from another neighbor AS against eBGP |
| r7     | 64500                       | `always-compare-med`                                             |
| r8     | 65001 (confed 64510)        | confederation member, default MED rules                          |
| r9     | 65001 (confed 64510)        | confederation member, `bestpath med confed`                      |
| s2, s3 | 64500                       | iBGP senders                                                     |
| s4     | 64496                       | eBGP sender                                                      |
| s5, s6 | 65002, 65003 (confed 64510) | confederation senders                                            |

s2 and s3 prepend one AS in their outbound route maps, which makes that AS
the neighbor AS of the path. Every sender sets the MED there. Each prefix
reaches its router under test on two paths with the same local preference,
AS-path length and origin. s2 has a lower router ID than s3, and s5 than s6.

| Router | Prefix           | Paths (sender, AS path, MED)      | Selects | Why                                                                                                                                                        |
| ------ | ---------------- | --------------------------------- | ------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- |
| r1     | 192.0.2.64/26    | s2 `64496` 10; s4 `64496` 100     | s2      | same neighbor AS: the MED is compared before eBGP over iBGP                                                                                                |
| r1     | 192.0.2.128/26   | s2 `64497` 100; s3 `64497` 10     | s3      | control: two iBGP paths from neighbor AS 64497; s3 has the lower MED                                                                                       |
| r1     | 192.0.2.192/26   | s2 `64496` 100; s4 `64496` 10     | s4      | control: the eBGP path from s4 also has the lower MED                                                                                                      |
| r5     | 192.0.2.0/26     | s2 `64496` 100; s3 `64497` 10     | s2      | neighbor ASes differ so the MED is not compared; s2 has the lower router ID                                                                                |
| r6     | 198.51.100.0/26  | s2 `64497` 10; s4 `64496` 100     | s4      | neighbor ASes differ so the MED is not compared; the eBGP path from s4 wins                                                                                |
| r7     | 198.51.100.64/26 | s2 `64496` 100; s3 `64497` 10     | s3      | always-compare-med: s3 has the lower MED                                                                                                                   |
| r8     | 203.0.113.0/26   | s5 `(65002)` 100; s6 `(65003)` 10 | s5      | confederation-only AS paths: the MED is not compared; s5 has the lower router ID; r8 sets `bgp bestpath tie-break router-id`, so the router ID breaks ties |
| r9     | 203.0.113.0/26   | s5 `(65002)` 100; s6 `(65003)` 10 | s6      | bestpath med confed: s6 has the lower MED; r9 sets `bgp bestpath tie-break router-id`, so the router ID breaks ties                                        |

`checks.yaml` verifies the next hop each router under test installs.

Sickbay:

- r1: batfish/batfish#10525 (MED compared after eBGP over iBGP).
- r5: batfish/batfish#10260 (MED compared across neighbor ASes).
- r8, r9 BGP RIB: batfish/batfish#10540 (confederation sessions are not established).
- r8, r9 main RIB: batfish/batfish#10541 (confederation routes get the eBGP admin distance).
- s2-s6 interface properties: batfish/lab-validation#43.

## Build

Built with `lab_builder` on an EC2 host (see `infra/README.md`).
