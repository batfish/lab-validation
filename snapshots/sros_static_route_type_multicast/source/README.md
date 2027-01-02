# sros_static_route_type_multicast: static routes of route-type multicast

This lab records what SR OS does with a static route configured with
`route-type multicast` (batfish/batfish#11071): whether it is installed in the
unicast route table, and whether it forwards unicast traffic.

## Topology

Two Nokia SR-SIM routers (SR OS 26.3.R1) on one link:

| Node | Interface              | Address         |
| ---- | ---------------------- | --------------- |
| r1   | `system`               | 1.1.1.1/32      |
| r1   | `to-r2` (1/1/c1/1)     | 10.0.0.0/31     |
| r2   | `system`               | 2.2.2.2/32      |
| r2   | `to-r1` (1/1/c1/1)     | 10.0.0.1/31     |
| r2   | `lo-mcast-only`        | 192.0.2.1/32    |
| r2   | `lo-mcast-and-unicast` | 198.51.100.1/32 |
| r2   | `lo-unicast`           | 203.0.113.1/32  |

r1's static routes, in the order of its startup config:

| Prefix          | route-type  | Target            |
| --------------- | ----------- | ----------------- |
| 192.0.2.0/24    | `multicast` | next-hop 10.0.0.1 |
| 198.51.100.0/24 | `multicast` | next-hop 10.0.0.1 |
| 198.51.100.0/24 | `unicast`   | blackhole         |
| 203.0.113.0/24  | `unicast`   | next-hop 10.0.0.1 |

203.0.113.0/24 is the control. No routing protocol runs, so the lab has no
sessions.

## What the device does

- r1's unicast route table (`show router route-table`, and
  `info json /state router "Base" route-table` under `nokia-state:unicast`)
  has no route for 192.0.2.0/24, a blackhole for 198.51.100.0/24, and
  203.0.113.0/24 via 10.0.0.1.
- r1's multicast route table (`show router route-table mcast-ipv4`) has
  192.0.2.0/24 and 198.51.100.0/24, both via 10.0.0.1, and not
  203.0.113.0/24.
- `show router static-route` lists only the two unicast routes.
- A ping from r1 (source 10.0.0.0) to 192.0.2.1 and to 198.51.100.1 fails
  with `No route to destination`; a ping to 203.0.113.1 succeeds.
- Disabling the unicast blackhole of 198.51.100.0/24 removes that prefix
  from the unicast route table: the multicast route does not take its place.
- In its running config (`admin show configuration`) SR OS prints the
  `unicast` entry of 198.51.100.0/24 before the `multicast` one, though the
  startup config has them the other way round. `checks.yaml` sets
  `configs_from_startup`, so that Batfish reads the startup config with the
  `multicast` entry first; the running config is in `show/<node>/`. The
  startup configs begin with the `# TiMOS-...` and `# Configuration format
version ...` comment lines that SR OS prints at the top of its own config,
  by which Batfish recognizes a file as SR OS.

The pings are recorded in `show/connectivity.yaml`. `checks.yaml` checks the
state above before collection and changes nothing.
