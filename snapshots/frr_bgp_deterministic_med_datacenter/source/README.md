# frr_bgp_deterministic_med_datacenter

Tests what `frr defaults datacenter` does to BGP best-path selection when
deterministic MED would change the result (batfish/batfish#10543).

The datacenter profile turns deterministic MED on: the running config has no
`bgp deterministic-med` line, and `show bgp ipv4 unicast <prefix>` marks the
best path from each neighbor AS (`bestpath-from-AS`). In FRR 10.7.1 those marks
do not decide the best path. FRR inserts each arriving path into the sorted
list of paths it already holds, comparing it pairwise with each path in turn,
so the selected path depends on the order in which the paths arrived.
Deterministic MED would never select a path that another path from the same
neighbor AS beats on MED. Here r1 does select one, and so does the control
router r5, which uses the traditional profile.

## Topology

Five containerlab `frr` nodes (FRR 10.7.1).

| Node | AS    | Profile     | Links                               |
| ---- | ----- | ----------- | ----------------------------------- |
| r1   | 65000 | datacenter  | eth1 10.0.12.0/31 to r2 eth1 (iBGP) |
|      |       |             | eth2 10.0.13.0/31 to r3 eth1 (iBGP) |
|      |       |             | eth3 10.0.14.0/31 to r4 eth1 (eBGP) |
| r5   | 65000 | traditional | eth1 10.0.25.0/31 to r2 eth2 (iBGP) |
|      |       |             | eth2 10.0.35.0/31 to r3 eth2 (iBGP) |
|      |       |             | eth3 10.0.45.0/31 to r4 eth2 (eBGP) |
| r2   | 65000 | traditional |                                     |
| r3   | 65000 | traditional |                                     |
| r4   | 65001 | traditional |                                     |

r1 is the router under test and r5 is the control. Neither has a policy that
changes a route, and neither advertises anything (`route-map NONE out`). r2, r3
and r4 each originate 192.0.2.0/24 and send it to both. The iBGP peers r2 and
r3 prepend an AS in their outbound route maps, and that AS becomes the
neighbor AS of the path. Every peer sets the MED there too. All three paths
have the same local preference, AS-path length and origin:

| Peer | Session | AS path | Neighbor AS | MED | Router ID  |
| ---- | ------- | ------- | ----------- | --- | ---------- |
| r2   | iBGP    | `65002` | 65002       | 50  | 10.255.0.2 |
| r3   | iBGP    | `65001` | 65001       | 10  | 10.255.0.3 |
| r4   | eBGP    | `65001` | 65001       | 100 | 10.255.0.4 |

Pairwise, the three paths form a cycle. r3 beats r4 on MED (same neighbor
AS). r4 beats r2 as eBGP over iBGP, with no MED comparison because the
neighbor ASes differ. r2 beats r3 on router ID, again with no MED comparison.

Both ends of each r4 session have `timers delayopen 30`, so r4's sessions come
up about 30 seconds after the iBGP sessions, and r4's path always arrives
last. Without the delay, the path each router selects changed from one deploy
to the next.

`configs/<node>.conf` are the startup `frr.conf` files. The snapshot's
`configs/<node>/<node>.cfg` wrap the collected running config in the
Cumulus concatenated format.

## Results

| Router | Profile     | Deterministic MED would select | FRR selects (`selectionReason`) |
| ------ | ----------- | ------------------------------ | ------------------------------- |
| r1     | datacenter  | r2 (10.0.12.1)                 | r4 (10.0.14.1), `Peer Type`     |
| r5     | traditional | n/a                            | r4 (10.0.45.1), `Peer Type`     |

With deterministic MED, r3 would be the best path from AS 65001 and r4 would
be out. Then r2 would beat r3 on router ID. On r1,
`show bgp ipv4 unicast 192.0.2.0/24` (not collected) does mark r3
`bestpath-from-AS 65001` and r2 `bestpath-from-AS 65002`, yet it selects r4.
r2 and r3 arrive first and r2 heads the list. r4 arrives last and beats r2 as
eBGP over iBGP, and nothing compares it with r3 again. r5 selects the same
path in the same way.

So with FRR 10.7.1, `frr defaults datacenter` does not change which path is
selected here. A model that applied deterministic MED to this config would
select r2 on r1, where the device selects r4.

`checks.yaml` verifies the next hop r1 and r5 install for 192.0.2.0/24.

## Build

Built with `lab_builder` (see `infra/README.md`):

```bash
sudo containerlab deploy -t topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name frr_bgp_deterministic_med_datacenter --collected-dir collected --snapshots-dir snapshots
```

Run `validate` once r4's sessions are up, about 30 seconds after the deploy.
