# frr_bgp_med_best_path

Tests where and when the MED is compared in BGP best-path selection
(RFC 4271, section 9.1.2.2):

- r1: the MED is compared before the eBGP-over-iBGP step (c before d).
- r5: the MED is compared only between paths from the same neighbor AS.
- r6: guards against fixing r1's issue without r5's. An eBGP and an iBGP
  path from different neighbor ASes, where the iBGP path has the lower MED.
  Correct selection needs both rules.

## Topology

Six containerlab `frr` nodes (FRR 10.7.1).

| Node | AS    | Links                               |
| ---- | ----- | ----------------------------------- |
| r1   | 64500 | eth1 10.0.12.0/31 to r2 eth1 (iBGP) |
|      |       | eth2 10.0.13.0/31 to r3 eth1 (iBGP) |
|      |       | eth3 10.0.14.0/31 to r4 eth1 (eBGP) |
| r2   | 64500 | eth2 10.0.25.1/31 to r5 eth1 (iBGP) |
|      |       | eth3 10.0.26.1/31 to r6 eth1 (iBGP) |
| r3   | 64500 | eth2 10.0.35.1/31 to r5 eth2 (iBGP) |
| r4   | 64496 | eth2 10.0.46.1/31 to r6 eth2 (eBGP) |
| r5   | 64500 |                                     |
| r6   | 64500 |                                     |

r1, r5 and r6 are the routers under test. None has a policy that changes a
route, and none advertises anything (`route-map NONE out`). r2, r3 and r4
originate the prefixes below. The iBGP peers r2 and r3 prepend one AS in
their outbound route maps, which makes that AS the neighbor AS of the path;
every peer sets the MED there too. Each prefix reaches its router under test
on two paths with the same local preference, AS-path length and origin:

| Router | Prefix          | Path 1 (peer, AS path, MED) | Path 2 (peer, AS path, MED) |
| ------ | --------------- | --------------------------- | --------------------------- |
| r1     | 192.0.2.64/26   | r2 iBGP, `64496`, 10        | r4 eBGP, `64496`, 100       |
| r1     | 192.0.2.128/26  | r2 iBGP, `64497`, 100       | r3 iBGP, `64497`, 10        |
| r1     | 192.0.2.192/26  | r2 iBGP, `64496`, 100       | r4 eBGP, `64496`, 10        |
| r5     | 192.0.2.0/26    | r2 iBGP, `64496`, 100       | r3 iBGP, `64497`, 10        |
| r6     | 198.51.100.0/26 | r2 iBGP, `64497`, 10        | r4 eBGP, `64496`, 100       |

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format.

## Results

FRR's selection (`show bgp vrf all ipv4 unicast json`, field
`selectionReason`):

| Router | Prefix          | Selects            | Reason                                                      |
| ------ | --------------- | ------------------ | ----------------------------------------------------------- |
| r1     | 192.0.2.64/26   | r2 (iBGP), MED 10  | MED: compared before eBGP over iBGP                         |
| r1     | 192.0.2.128/26  | r3, MED 10         | MED (control: two iBGP paths)                               |
| r1     | 192.0.2.192/26  | r4 (eBGP), MED 10  | MED (control: the eBGP path also has the lower MED)         |
| r5     | 192.0.2.0/26    | r2, MED 100        | Router ID: neighbor ASes differ, so the MED is not compared |
| r6     | 198.51.100.0/26 | r4 (eBGP), MED 100 | Peer Type: neighbor ASes differ, so the MED is not compared |

Batfish disagrees on two prefixes. Each is on its own router, so each
router's sickbay entries name one issue:

- r1, 192.0.2.64/26: Batfish selects r4. It prefers eBGP over iBGP before it
  compares the MEDs (batfish/batfish#10525).
- r5, 192.0.2.0/26: Batfish selects r3. It compares the MEDs of paths from
  different neighbor ASes (batfish/batfish#10260).

r6 agrees today only because Batfish prefers eBGP over iBGP before it
compares the MEDs, so r6 is not sickbayed. Fixing #10525 without #10260
makes Batfish select r2 there, and r6's tests fail.

`test_bgp_rib_routes` and `test_main_rib_routes` are sickbayed on r1 for
#10525 and on r5 for #10260. `checks.yaml` verifies the next hop each router
under test installs for each prefix.

Interface properties are sickbayed for the loopback bandwidth mismatch in
batfish/lab-validation#43.

## Build

Built with `lab_builder` on an EC2 host (see `infra/README.md`):

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name frr_bgp_med_best_path --collected-dir collected --snapshots-dir snapshots
```
