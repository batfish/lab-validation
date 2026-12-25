# iosxe_bgp_filter_list

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) peering eBGP in a line. The lab records what IOS-XE does with
the BGP neighbor command `filter-list <as-path-acl> in|out`, the
construct of batfish/batfish#8966.

```text
        10.0.13.0/24  Gi3            10.0.12.0/24  Gi2
  r3 ------------------------ r1 ------------------------ r2
  AS 65003                    AS 65001                    AS 65002
  advertises                  advertises                  advertises
   192.168.3.0/24              192.168.1.0/24              192.168.2.0/24
   192.168.33.0/24 (prepended)
```

r1 applies one filter-list in each direction:

```text
ip as-path access-list 5 permit ^$
ip as-path access-list 10 permit ^65003$
router bgp 65001
 address-family ipv4
  neighbor 10.0.12.2 filter-list 5 out
  neighbor 10.0.13.3 filter-list 10 in
```

- **Outbound, toward r2.** AS-path list 5 permits only an empty AS path,
  i.e. routes r1 originates. r2 receives 192.168.1.0/24 from r1 and not
  192.168.3.0/24, which r1 learned from r3.
- **Inbound, from r3.** r3 sends 192.168.3.0/24 with AS path `65003` and
  192.168.33.0/24 with `65003 65003 65003` (route-map `TO_R1` prepends).
  AS-path list 10 permits only `^65003$`, so r1 accepts 192.168.3.0/24
  and drops 192.168.33.0/24.

r1 applies no filter toward r3, so r3 receives 192.168.1.0/24 and
192.168.2.0/24. r2 applies no policy.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires all four BGP sessions up, 192.168.2.0/24 and
192.168.3.0/24 on r1, 192.168.1.0/24 on r2 and 192.168.2.0/24 on r3. No
check type tests that a route is absent, so the absence of
192.168.3.0/24 on r2 and of 192.168.33.0/24 on r1 is in the collected
output only.

## Batfish

Batfish parses `neighbor ... filter-list` on IOS but does not apply it
(batfish/batfish#8966). It predicts that r2 also learns 192.168.3.0/24
and that r1 also learns 192.168.33.0/24. `validation/sickbay.yaml`
records the failures this causes.
