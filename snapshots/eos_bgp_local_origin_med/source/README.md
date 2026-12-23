# eos_bgp_local_origin_med

The MED that Arista cEOS 4.36.0.1F (`service routing protocols model
multi-agent`) gives to routes it originates into BGP itself, shown in its own
BGP table and in what its eBGP and iBGP peers receive. The lab is for
batfish/batfish#10649.

r1 (AS 65001) originates one prefix per case. r2 (AS 65002) is its eBGP
peer and r3 (AS 65001) its iBGP peer (r1 sets `next-hop-self` toward r3). r1
has no outbound route-maps. r2 originates case J, which r1 receives over
eBGP and passes to r3. See `topology.clab.yml` for the links.

r1 can have only one `redistribute connected` and one `redistribute static`.
Cases B, B-eth, F and G share route-map `RM_CONN`, with one clause per case
that matches only that case's prefix.

| Case  | Prefix       | Originated on  | How                                                          | MED on originator | r2 receives | r3 receives |
| ----- | ------------ | -------------- | ------------------------------------------------------------ | ----------------- | ----------- | ----------- |
| A     | 10.1.1.0/24  | r1, Loopback1  | `network`, no route-map                                      | none              | 0           | 0           |
| A-eth | 10.1.13.0/24 | r1, Ethernet3  | `network`, no route-map                                      | none              | 0           | 0           |
| B     | 10.1.2.0/24  | r1, Loopback2  | `redistribute connected`, clause with no `set metric`        | none              | 0           | 0           |
| B-eth | 10.1.14.0/24 | r1, Ethernet4  | `redistribute connected`, clause with no `set metric`        | none              | 0           | 0           |
| C     | 10.1.3.0/24  | r1, Loopback3  | `network ... route-map`, no `set metric`                     | none              | 0           | 0           |
| D     | 10.1.4.0/24  | r1, Loopback4  | `network ... route-map`, `set metric 1`                      | 1                 | 1           | 1           |
| E     | 10.1.5.0/24  | r1, Loopback5  | `network ... route-map`, `set metric 0`                      | 0                 | 0           | 0           |
| F     | 10.1.6.0/24  | r1, Loopback6  | `redistribute connected`, `set metric 1`                     | 1                 | 1           | 1           |
| G     | 10.1.7.0/24  | r1, Loopback7  | `redistribute connected`, `set metric 0`                     | 0                 | 0           | 0           |
| H1    | 10.1.8.0/24  | r1, Loopback8  | `network ... route-map RM_H`, clause 10 `set metric 7`       | 7                 | 7           | 7           |
| H2    | 10.1.9.0/24  | r1, Loopback9  | `network ... route-map RM_H`, clause 20 with no `set metric` | none              | 0           | 0           |
| I     | 10.1.10.0/24 | r1, Null0      | `redistribute static`, route-map with no `set metric`        | none              | 0           | 0           |
| J     | 10.2.10.0/24 | r2, Null0      | `redistribute static`, no route-map                          | none (on r2)      | r1: 0       | 0           |
| K     | 10.1.11.0/31 | r1, Loopback10 | `network` for a connected /31, no route-map                  | none              | 0           | 0           |
| L     | 10.1.12.1/32 | r1, Loopback11 | `network` for a connected /32, no route-map                  | none              | 0           | 0           |

"none" means the path in `show ip bgp vrf all | json` has no `med` key; the
validator reads that as 0.

Results:

- No route that EOS originates has an implicit MED: not for connected
  routes of any length (/24, /31, /32), whether the interface is a loopback
  or an Ethernet, whether they come from `network` or `redistribute
connected`, and not for static routes.
- A MED set by a route-map on `network` or `redistribute` shows in the
  originator's BGP table and is sent unchanged to both eBGP and iBGP peers.
  That includes `set metric 1`.

Older EOS behaves differently: in `eos_ebgp_loop_prevention` (vEOS
4.23.0.1F, no `service routing protocols model` line), d2 shows MED 1 for
`network 192.168.122.0/24`, a connected /24 on an Ethernet interface, and
its peers receive 0. EOS 4.36 has no routing-model setting, so this lab
cannot test the older model.

`checks.yaml` verifies r1's two sessions are established, that r1's
Ethernet3 and Ethernet4 are up, that r2 and r3 have every prefix r1
originates, and that r1 and r3 have r2's prefix. It does not check MEDs,
which are what the lab records.

## Build

Built with `lab_builder` on an EC2 host (see `infra/README.md`).
