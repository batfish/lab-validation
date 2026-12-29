# iosxe_bgp_auto_summary

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) peering eBGP. The lab records what IOS-XE does with a BGP
`network` statement for a classful network when `auto-summary` is
configured under the BGP process and only a subnet of that network is in
the routing table: the construct of batfish/batfish#6072.

```text
           192.0.2.0/31
  r1 Gi2 ---------------- Gi2 r2
  .0                       .1
  AS 65001                 AS 65002
  auto-summary             no auto-summary (the default)
```

## What the device does

With `auto-summary`, a `network` statement whose mask is the classful mask
(IOS-XE stores `network A.B.C.D mask <classful mask>` as `network A.B.C.D`)
is originated into BGP when any subnet of that classful network is in the
routing table. Without `auto-summary`, the network must be in the routing
table with exactly that mask. A `network` statement with a mask other than
the classful one needs an exact match either way.

| Router | Statement                                | In the RIB                       | Originated? |
| ------ | ---------------------------------------- | -------------------------------- | ----------- |
| r1     | `network 192.0.2.0` (/24, class C)       | connected 192.0.2.0/31 on Gi2    | yes         |
| r1     | `network 10.0.0.0` (/8, class A)         | connected 10.1.1.1/32 on Lo1     | yes         |
| r1     | `network 172.16.1.0 mask 255.255.255.0`  | connected 172.16.1.0/25 on Lo2   | no          |
| r2     | `network 203.0.113.0 mask 255.255.255.0` | connected 203.0.113.0/24 on Lo1  | yes         |
| r2     | `network 198.51.100.0` (/24, class C)    | connected 198.51.100.0/25 on Lo2 | no          |

r1 originates 10.0.0.0/8 and 192.0.2.0/24 with next hop 0.0.0.0 in its BGP
table and does not install them in its own routing table; r2 learns both
and installs them as BGP routes via 192.0.2.0. Shutting r1's Loopback1
withdraws 10.0.0.0/8, and bringing it back up originates it again.

The first case is the one of batfish/batfish#6072, where an interface in
196.237.202.250/31 and `network 196.237.202.0` under `auto-summary`
gave neighbors 196.237.202.0/24; the lab uses documentation addresses.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`. IOS-XE does not
print `no auto-summary` in r2's running config, since it is the default.

## Checks

`checks.yaml` requires the link and the BGP session up on both routers,
r2's 203.0.113.0/24 at r1, and 192.0.2.0/24 and 10.0.0.0/8 at r2. No
check type tests that a route is absent, so 172.16.1.0/24 and
198.51.100.0/24, which neither router originates, are in the collected
`show ip bgp all` and `show ip route` only.
