# eos_bgp_import_localpref

How Arista cEOS 4.36.0.1F (`service routing protocols model multi-agent`)
applies `neighbor <addr> import-localpref <value>`: the local preference
given to every route received from that neighbor, without a route-map.
The lab is for batfish/batfish#504.

r1 (AS 65001) originates 10.1.1.0/24 and 10.1.2.0/24 with `network`
statements and sends both to r2 (AS 65002) over two parallel eBGP sessions,
one per link (see `topology.clab.yml`). On r2:

- the session to 10.0.12.0 is plain;
- the session to 10.0.13.0 has `import-localpref 200` and the inbound
  route-map `RM_IN`, which sets `local-preference 300` on 10.1.2.0/24
  only and permits every other route unchanged.

Both paths of each prefix come from the same router (router ID 1.1.1.1)
with the same AS path, origin, and MED. r2 installs the path with the
higher local preference, so `import-localpref` shows in r2's main RIB next
hop as well as in its BGP table.

| Prefix      | Path from 10.0.13.0: what sets LOCAL_PREF      | r2 LOCAL_PREF (10.0.13.0 / 10.0.12.0) | r2 best path, next hop |
| ----------- | ---------------------------------------------- | ------------------------------------- | ---------------------- |
| 10.1.1.0/24 | `import-localpref 200`, route-map sets nothing | 200 / 100                             | 10.0.13.0 (Ethernet2)  |
| 10.1.2.0/24 | `import-localpref 200` and route-map `set 300` | 300 / 100                             | 10.0.13.0 (Ethernet2)  |

Results:

- `import-localpref` sets LOCAL_PREF on every route received from the
  neighbor, and the route with the higher value wins best-path selection.
- When the inbound route-map also sets `local-preference`, the route-map's
  value is what is installed (300, not 200).

The result did not change across separate deployments, a hard reset of all
sessions, a reset of the 10.0.13.0 session alone (which makes its paths the
newer ones), and the two sessions brought up in either order.

`checks.yaml` verifies that both of r2's sessions are established, that
r2 has both prefixes, and that for each r2 uses the path from 10.0.13.0, so
that path has arrived. It does not check the local preferences, which are
what the lab records.

## Build

Built with `lab_builder` (see `infra/README.md`).
