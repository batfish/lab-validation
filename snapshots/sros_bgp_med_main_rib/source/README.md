# sros_bgp_med_main_rib

Does a BGP route's MED decide anything in Nokia SR OS's main route table?
Asked by batfish/lab-validation#198.

The SR OS route table does not carry the BGP MED: a BGP route's metric there
is the IGP cost to its next hop (0 for a directly connected eBGP peer). The
MED lives in the BGP RIB. Batfish puts the MED into the main-RIB metric of a
BGP route, and its main RIB chooses between routes to one prefix by
administrative distance and then by metric. This lab shows the two places
where that could matter on r1, the router under test:

- **A. MED tie-break between two BGP paths** (`100.64.1.0/24`). r2 and r3 are
  both in AS 65002 and both advertise the prefix with the same AS path and
  origin; r2 sets MED 50, r3 MED 10. The MED is compared (same neighbor AS),
  so the path through r3 (next hop 10.0.1.1) wins, although r2 has the
  lower router ID and peer address. This is a BGP best-path decision; the main
  RIB gets only its winner.
- **B. BGP route against a static route at the same preference.** r1 has a
  static route at preference 170 (the BGP preference) via 10.0.1.1 for each of
  three prefixes that r2 (next hop 10.0.0.1) also advertises. The static
  route's metric is the default 1, and r2's MED is set below, equal to and
  above it:

  | Prefix            | MED from r2 | Static (pref 170, metric 1) |
  | ----------------- | ----------- | --------------------------- |
  | `198.51.100.0/24` | 0           | via 10.0.1.1                |
  | `192.0.2.0/24`    | 1           | via 10.0.1.1                |
  | `203.0.113.0/24`  | 2           | via 10.0.1.1                |

  SR OS (SR-SIM 26.3.R1) installs the **static route** for all three prefixes
  and marks r2's BGP paths valid but not best (`best-route false`,
  `in-rtm false`). At equal preference it prefers the static route whatever
  the MED: raising the static metric to 100, above every MED, does not change
  that. Batfish breaks the tie on the main-RIB metric, which for a BGP route
  is its MED: it installs BGP for MED 0, BGP and static (ECMP) for MED 1 and
  the static route for MED 2. The two r1 tests this fails are expected
  failures in `validation/sickbay.yaml`.

Case A matches Batfish: r1 installs 100.64.1.0/24 via r3 (MED 10).

The device's choice did not depend on order or timing. It was the same across
fresh deployments, hard-clearing and admin-flapping each session in both
orders, and disabling, deleting and re-adding the static routes after BGP had
installed its routes. BGP took the three case-B prefixes only while the
static routes were absent, and lost them as soon as the static routes returned.

## Topology

Three `nokia_srsim` nodes (SR-SIM 26.3.R1, type SR-1). The containerlab
endpoint `e1-1-c1-1` is SR OS port `1/1/c1/1`.

| Node | AS    | System  | Port     | Address     | Peer |
| ---- | ----- | ------- | -------- | ----------- | ---- |
| r1   | 65001 | 1.1.1.1 | 1/1/c1/1 | 10.0.0.0/31 | r2   |
|      |       |         | 1/1/c2/1 | 10.0.1.0/31 | r3   |
| r2   | 65002 | 2.2.2.2 | 1/1/c1/1 | 10.0.0.1/31 | r1   |
| r3   | 65002 | 3.3.3.3 | 1/1/c1/1 | 10.0.1.1/31 | r1   |

r2 and r3 originate their prefixes from blackhole static routes, exported
with an explicit `metric set` (the MED) per prefix, so every prefix has origin
incomplete. r1 accepts everything and advertises only its system address.
r2 and r3 do not peer with each other. All sessions are expected up.

SR-SIM needs a Nokia license: the topology's `license:` key points at it.
