# iosxe_set_metric_negative

One Cisco CSR1000v router (containerlab `cisco_csr1000v`, IOS-XE 17.03.08a)
and one FRR router. The lab records what IOS-XE does with a signed `set
metric` (`set metric -N`, `set metric +N`) in a route-map, in the two places
a BGP speaker applies one: on `redistribute` into BGP, and outbound to a BGP
neighbor. It was built for batfish/batfish#6338.

```text
   r1 (AS 65001) Gi2 ---- eth1 e1 (AS 65002)
   router ID 10.255.0.1         router ID 10.255.0.2
```

| Link             | Subnet      | Use               |
| ---------------- | ----------- | ----------------- |
| r1 Gi2 - e1 eth1 | 10.0.1.0/30 | eBGP, OSPF area 0 |

r1 redistributes five static routes to Null0 into BGP through route-map
`REDIST`, and two OSPF routes it learns from e1 through route-map
`REDIST-OSPF`. Static routes have metric 0; the two OSPF routes are e1's
loopback addresses, advertised with cost 50, so r1 holds them with OSPF
metric 51. That tells a metric set absolutely from one added to or taken
from the source route's metric. r1 then sends the five static prefixes to e1
through route-map `TO-E1`, which sets a signed metric on two of them. It does
not send the two OSPF prefixes back to e1, which has them as connected
routes. e1 originates nothing in BGP.

| Prefix          | Source metric | `REDIST` / `REDIST-OSPF` | `TO-E1` (out)     |
| --------------- | ------------- | ------------------------ | ----------------- |
| 192.0.2.0/24    | 0 (static)    | `set metric -100`        | —                 |
| 198.18.0.0/24   | 0 (static)    | `set metric -294967295`  | —                 |
| 198.51.100.0/24 | 0 (static)    | `set metric +100`        | —                 |
| 203.0.113.0/24  | 0 (static)    | `set metric 1000`        | `set metric -100` |
| 198.18.1.0/24   | 0 (static)    | `set metric 1000`        | `set metric +100` |
| 172.16.0.1/32   | 51 (OSPF)     | `set metric -5`          | not sent          |
| 172.16.1.1/32   | 51 (OSPF)     | `set metric +5`          | not sent          |

`-294967295` is the value in batfish/batfish#6338.

## What the device does

On redistribution, IOS-XE ignores the sign and sets the MED to the value:
r1 holds 192.0.2.0/24 with metric 100, 198.18.0.0/24 with 294967295,
198.51.100.0/24 with 100, and both OSPF routes with 5, not 46 or 56
(`show/r1/show_ip_bgp_all.txt`). e1 receives 192.0.2.0/24 with MED 100 and
198.18.0.0/24 with MED 294967295.

Outbound to a neighbor, the sign is relative to the route's MED: e1 receives
203.0.113.0/24 with MED 900 and 198.18.1.0/24 with MED 1100, from r1's 1000
(`show/e1/`).

The result was the same over two deploys from scratch, a hard clear of r1's
BGP session, a soft outbound clear, a shutdown and re-enable of r1's Gi2, and
bringing the eBGP session up only after OSPF had been reset and come back.

Batfish applies a signed `set metric` as a decrement or increment of the
route's metric in both places (batfish/batfish#6338). On redistribution it
predicts 0 for 192.0.2.0/24 and 198.18.0.0/24 (0 minus N, floored at 0), 46
and 56 for the OSPF routes, and 100 for 198.51.100.0/24, which agrees with
the device only because the source metric is 0. Outbound it matches the
device. r1's `test_bgp_rib_routes` and e1's `test_bgp_rib_routes` and
`test_main_rib_routes` are expected failures in `validation/sickbay.yaml`.
