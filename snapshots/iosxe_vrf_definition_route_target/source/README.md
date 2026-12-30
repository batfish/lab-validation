# iosxe_vrf_definition_route_target

One Cisco CSR1000v router (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) with four VRFs that carry a description, a route
distinguisher, and route-targets. Three use `vrf definition`, as quoted
in batfish/batfish#8105, and Batfish parses them. The fourth uses the
older `ip vrf` form, where Batfish reports the rd and route-target lines
as unrecognized, with the parser context of the warnings in that issue,
and does not import the routes that IOS-XE imports.

The two forms, with the route-targets under `address-family ipv4` in one
and directly under the VRF in the other:

```text
vrf definition Sales                ip vrf Support
 description Sales                   description Support
 rd 100:1000                         rd 100:4000
 !                                   route-target export 10:4000
 address-family ipv4                 route-target import 10:1000
  route-target export 10:1000
  route-target import 10:1000
 exit-address-family
```

Each VRF has one loopback, and `router bgp 65001` redistributes the
connected routes of each VRF (`address-family ipv4 vrf <name>`). r1 has
no links and no BGP neighbors. BGP imports routes between the VRFs on
the router itself by route-target:

| VRF       | Form           | Loopback    | Export RT | Import RT | Imported routes            |
| --------- | -------------- | ----------- | --------- | --------- | -------------------------- |
| Sales     | vrf definition | 10.1.1.1/32 | 10:1000   | 10:1000   | none                       |
| Marketing | vrf definition | 10.2.2.2/32 | 10:2000   | 10:1000   | 10.1.1.1/32 (from Sales)   |
| Lab       | vrf definition | 10.3.3.3/32 | 10:3000   | 10:4000   | 10.4.4.4/32 (from Support) |
| Support   | ip vrf         | 10.4.4.4/32 | 10:4000   | 10:1000   | 10.1.1.1/32 (from Sales)   |

What IOS-XE does: it accepts every line of both forms and keeps them in
its running-config as written. `show vrf detail` (not among the
collected files) lists each VRF's description, its default RD, and its
export and import route-targets, and labels Support "Old CLI format,
supports IPv4 only". Each imported route is in the importing VRF's RIB as
a BGP route through the exporting VRF's loopback (`B 10.1.1.1 is directly
connected, Loopback1` in `show ip route vrf Marketing` and `show ip route
vrf Support`; `B 10.4.4.4 ... Loopback4` in `show ip route vrf Lab`).
`show ip bgp all` lists the routes under each VRF's route distinguisher.

The imported routes were the same on every boot, after `clear ip bgp *`,
and after the exporting loopbacks were shut down and brought back up
(Loopback4 first, then Loopback1): they leave with their source and
return with it.

## Startup configs

`configs/r1.cfg` is IOS CLI. vrnetlab prepends a bootstrap config that
creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Checks

`checks.yaml` requires the four loopbacks up, each VRF's connected
route, and the three imported routes. The absence of imported routes
in Sales is in the collected `show ip route vrf Sales` only: no check
type tests that a route is absent.
