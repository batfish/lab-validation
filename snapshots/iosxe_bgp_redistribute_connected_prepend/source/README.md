# iosxe_bgp_redistribute_connected_prepend

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) peering eBGP. The lab records what IOS-XE does with
`redistribute connected route-map <rm>` under `router bgp` when the
route-map sets `set as-path prepend`, the case of batfish/batfish#6334.
IOS-XE redistributes the connected routes through the prepending clauses
just as it does through an empty permit clause, and does not apply the
prepend: the routes are in r1's BGP table with an empty AS path (`Local`)
and reach r2 with AS path `65001`.

```text
        10.0.12.0/24
  r1 Gi2 ---------------- Gi2 r2
  AS 65001                AS 65002
```

r1 has four loopbacks and redistributes its connected routes through
the route-map `REDIST_CONN`. r2 has no policy.

| Prefix         | REDIST_CONN clause              | AS path on r2 |
| -------------- | ------------------------------- | ------------- |
| 192.168.1.0/24 | 10: `set as-path prepend 65001` | `65001`       |
| 192.168.3.0/24 | 20: `set as-path prepend 65009` | `65001`       |
| 192.168.4.0/24 | 30: `set as-path prepend 65002` | `65001`       |
| 192.168.2.0/24 | 40: empty permit                | `65001`       |

65002 is r2's own AS: had r1 prepended it, r2 would discard
192.168.4.0/24 as an AS path loop. It keeps the route, since the prepend
is not applied. This is the case of the configs attached to
batfish/batfish#6334,
where the prepended AS is the receiving neighbor's.

The link subnet 10.0.12.0/24 also matches clause 40; r2 prefers its own
connected route for it. r2 originates 192.168.20.0/24, which r1 learns.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires both BGP sessions up, r2's subnet on r1, and all
four of r1's redistributed loopbacks on r2. No session in the lab is
meant to stay down.
