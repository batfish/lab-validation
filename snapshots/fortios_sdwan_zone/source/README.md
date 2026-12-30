# fortios_sdwan_zone: an SD-WAN zone in firewall policies and a static route

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3), a LAN
host `h2` and a provider router `isp` (both FRR). port3 and port4 are the
two members of the SD-WAN zone `virtual-wan-link` (`config system sdwan`),
each with its gateway on `isp`. A static route names the zone with
`set sdwan-zone`, and the two firewall policies name the zone as their
`dstintf` and `srcintf`. This is the construct of batfish/batfish#10688.

```text
                                   port3 10.100.1.2/30 --- eth1 10.100.1.1
  h2 eth1 10.1.1.10 --- port2 10.1.1.1  fgt                          isp  lo 10.9.9.1/24
                                   port4 10.100.1.6/30 --- eth2 10.100.1.5
```

| object          | configuration                                                                 |
| --------------- | ----------------------------------------------------------------------------- |
| SD-WAN member 1 | `port3`, gateway 10.100.1.1                                                   |
| SD-WAN member 2 | `port4`, gateway 10.100.1.5                                                   |
| static route 1  | `dst 10.9.9.0/24`, `sdwan-zone "virtual-wan-link"`, distance 1                |
| policy 1        | `LAN-TO-WAN-443`: `port2` to `virtual-wan-link`, tcp/443, accept              |
| policy 2        | `WAN-TO-SRV-443`: `virtual-wan-link` to `port2`, tcp/443 to 10.1.1.10, accept |

No other policy exists, so traffic that neither policy matches meets the
implicit deny (policy 0). No routing protocol runs; `isp` has static routes
back to the LAN through both links.

## What the device does

**Static route.** The route on the zone becomes one route through each
member, to that member's gateway. `get router info routing-table all`
(`show/fgt/get_router_info_routing-table_all.txt`) shows

```text
S       10.9.9.0/24 [1/0] via 10.100.1.1, port3, ...
                    [1/0] via 10.100.1.5, port4, ...
```

With a member's interface administratively down, its next hop leaves the
route; with both down, the route is gone.

**Policies.** A zone in a policy stands for its members. The FortiGate's
own policy lookup (`diagnose firewall iprope lookup`), which `checks.yaml`
runs for each packet below, reports:

| packet                               | in on | device policy     | verdict |
| ------------------------------------ | ----- | ----------------- | ------- |
| tcp 10.1.1.10:40000 -> 10.9.9.10:443 | port2 | 1                 | permit  |
| tcp 10.1.1.10:40000 -> 10.9.9.10:22  | port2 | 0 (implicit deny) | deny    |
| tcp 10.9.9.10:40000 -> 10.1.1.10:443 | port3 | 2                 | permit  |
| tcp 10.9.9.10:40000 -> 10.1.1.10:443 | port4 | 2                 | permit  |
| tcp 10.9.9.10:40000 -> 10.1.1.10:22  | port3 | 0 (implicit deny) | deny    |

The lookup for a packet in on port2 also depends on the route: with both
members down, so that 10.9.9.0/24 has no route, the tcp/443 lookup from the
LAN returned policy 0.

`validation/filter_matches.json` records the permit and deny verdicts for
Batfish's cross-zone filters `zone~port2~to~zone~virtual-wan-link` and
`zone~virtual-wan-link~to~zone~port2`, the names Batfish gives the filters
between a `config system zone` zone and an interface. The lab test
`test_filter_matches` asks Batfish's `testFilters` for the same packets.

## What Batfish does

Before batfish/batfish#10688 is fixed, Batfish reports every line of
`config system sdwan` and `set sdwan-zone` as "This syntax is
unrecognized". It drops static route 1 ("device must be set"), so
10.9.9.0/24 is missing from its main RIB, and drops both policies
(`virtual-wan-link` is undefined), so no filter for the zone exists.

## Notes

- The collected configuration (`configs/fgt/show.txt`) does not show
  `set zone "virtual-wan-link"` under the members: it is the default, and
  `show` leaves it out. The startup config sets it.
- The zone route is not a default route. vrnetlab's management default
  route (`edit 9999`, via port1) is already there, and FortiOS 8.0.3
  refuses a zone route to the same destination: "You cannot have
  duplicated routes on SD-WAN and non-SD-WAN interfaces" (return code
  -9100), which fails the boot.
- The default `config system sdwan` of the VM also has health checks
  (`Default_DNS` and others) that no member uses; no SD-WAN rule
  (`config service`) is configured, so nothing chooses between members.
- As in the other FortiOS labs, the evaluation VM does not forward traffic,
  so the verdicts come from the policy lookup and no traffic is sent. The
  addresses are short so that each lookup command fits on one line of the
  FortiGate's 80-column terminal.
- Taking an `isp` interface down does not take the FortiGate port down
  (the VM's link stays up), and with no health check on the members the
  route keeps both next hops.
