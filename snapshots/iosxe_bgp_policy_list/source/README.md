# iosxe_bgp_policy_list

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) peering eBGP over one link. The lab records what IOS-XE does
with a route-map that matches an `ip policy-list`, the construct of
batfish/batfish#8761.

```text
          10.0.12.0/24  GigabitEthernet2
  r1 -------------------------------------- r2
  AS 65001                                  AS 65002
  advertises 192.168.1.0/24     advertises 192.168.2.0/24
                                           192.168.3.0/24
```

r1 applies route-map `FROM_R2` inbound on its session to r2:

```text
ip prefix-list ONE seq 5 permit 192.168.2.0/24
ip policy-list ONE permit
 match ip address prefix-list ONE
route-map FROM_R2 permit 10
 match policy-list ONE
```

The device accepts these lines, and r1 installs 192.168.2.0/24 from r2
but not 192.168.3.0/24: the policy-list matches only the prefixes its
prefix list permits, and the route-map's implicit deny drops the rest.
The collected `show ip route` and `show ip bgp all` of r1 show this.

r2 applies no policy and installs 192.168.1.0/24 from r1.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires both BGP sessions up, 192.168.2.0/24 on r1 and
192.168.1.0/24 on r2. No check type tests that a route is absent, so the
absence of 192.168.3.0/24 on r1 is in the collected output only.

## Batfish

Batfish does not model `ip policy-list` on IOS (batfish/batfish#8761):
it ignores the `ip policy-list` block and the `match policy-list` line,
so it leaves `FROM_R2 permit 10` without a match condition and predicts
that r1 also installs 192.168.3.0/24. `validation/sickbay.yaml` records
the failures this causes.
