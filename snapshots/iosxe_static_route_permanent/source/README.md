# iosxe_static_route_permanent

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) for IPv4 static routes with the `permanent` keyword
(batfish/batfish#6322).

```text
          10.0.12.0/24  GigabitEthernet2  (up)
  r1 -------------------------------------- r2
     --------------------------------------
          10.0.13.0/24  GigabitEthernet3  (both ends shut down)
  Loopback0 10.255.0.1/32       Loopback0 10.255.0.2/32
```

r1's GigabitEthernet3 is `shutdown` in the startup config, so it never
comes up: 10.0.13.0/24 is not connected on r1 and the next hop 10.0.13.2
does not resolve. r1 holds four static routes:

| Prefix           | Next hop  | `permanent` | In r1's RIB   |
| ---------------- | --------- | ----------- | ------------- |
| 203.0.113.0/24   | 10.0.12.2 | yes         | installed     |
| 203.0.113.128/25 | 10.0.12.2 | no          | installed     |
| 192.0.2.0/24     | 10.0.13.2 | yes         | not installed |
| 192.0.2.128/25   | 10.0.13.2 | no          | not installed |

`permanent` does not install a route whose next hop has never resolved.
`show ip static route` lists 192.0.2.0/24 as `[N P]` (non-active,
permanent) and it is absent from `show ip route`; `clear ip route *`
leaves it absent.

`permanent` changes the RIB only after an interface goes down. If
GigabitEthernet3 is brought up and then shut again, 192.0.2.0/24 stays
in the RIB (`[A P]`) and 192.0.2.128/25 is withdrawn. After `clear ip
route *` the permanent route leaves the RIB, though `show ip static
route` still marks it `[A P]`, and it returns only when the interface
flaps again. Which way it goes depends on the interface's history, not
on the configuration. This lab therefore records only the case the
configuration decides: an interface that is down from boot.

The routes to 192.0.2.0/24 and 192.0.2.128/25 are absent by design, and
the GigabitEthernet3 link is down by design, so `checks.yaml` has no
checks for them. The link exists only so that r1 has a GigabitEthernet3
(vrnetlab gives a CSR a NIC only for a linked endpoint). r2 leaves its
end unconfigured, in the default `shutdown`, so that neither end is up.
r2 answers on GigabitEthernet2 and has a static route back to r1's
loopback.

## Batfish

Batfish reads `permanent` as the name of a next-hop interface: it
reports an undefined reference to interface `permanent` on both
permanent routes, and installs neither. So it is missing 203.0.113.0/24
on r1, which the device installs. `validation/sickbay.yaml` marks
`test_main_rib_routes` on r1 as an expected failure for
batfish/batfish#6322. Batfish agrees with the device on the other three
routes: on 192.0.2.0/24 only because it drops every permanent route.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_static_route_permanent --collected-dir collected --snapshots-dir snapshots
```
