# frr_bgp_local_as

Tests the AS path FRR sends and receives on an eBGP session with each
`neighbor X local-as` mode: bare, `no-prepend` and `no-prepend
replace-as` (batfish/batfish#6147).

## Topology

Two containerlab `frr` nodes (FRR 10.7.1) joined by three eBGP sessions.

| r1 (AS 65001) | r2 (AS 65002) | Subnet       | r1's mode                              |
| ------------- | ------------- | ------------ | -------------------------------------- |
| eth1          | eth1          | 10.0.12.0/31 | `local-as 65101`                       |
| eth2          | eth2          | 10.0.12.2/31 | `local-as 65102 no-prepend`            |
| eth3          | eth3          | 10.0.12.4/31 | `local-as 65103 no-prepend replace-as` |

r2 peers with each session's local-as as its remote-as. Each router
originates three prefixes and sends one over each session.

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format, the only form in which Batfish reads FRR
outside SONiC.

## Results

What FRR sends: with `replace-as`, the local-as alone; without it, the
local-as and then the process AS. What it receives: the local-as is
prepended to the received path unless `no-prepend` is set.

| Node | Prefix            | Mode                    | AS path       |
| ---- | ----------------- | ----------------------- | ------------- |
| r2   | 192.0.2.0/26      | bare                    | `65101 65001` |
| r2   | 192.0.2.64/26     | `no-prepend`            | `65102 65001` |
| r2   | 192.0.2.128/26    | `no-prepend replace-as` | `65103`       |
| r1   | 198.51.100.0/26   | bare                    | `65101 65002` |
| r1   | 198.51.100.64/26  | `no-prepend`            | `65002`       |
| r1   | 198.51.100.128/26 | `no-prepend replace-as` | `65002`       |

`test_bgp_rib_routes` compares these paths. `checks.yaml` verifies each
session and the session each prefix arrives on.

Batfish handles every mode as `no-prepend replace-as`
(batfish/batfish#6147). That is why `test_bgp_rib_routes` is sickbayed
on r2 for 192.0.2.0/26 and 192.0.2.64/26, and on r1 for 198.51.100.0/26.

## Build

```bash
# On the EC2 host:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name frr_bgp_local_as --collected-dir collected --snapshots-dir snapshots
```
