# iosxe_rip_redistribute_static

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running RIP version 2, for batfish/batfish#10707:
`redistribute static` under `router rip` advertises the router's static
routes to its RIP neighbors.

```text
  r1 Gi2 (.1) ------ 198.51.100.0/24 ------ Gi2 (.2) r2
  static 192.0.2.0/24 -> Null0
  redistribute static metric 1
```

r1 has a static route 192.0.2.0/24 to Null0 and redistributes it into RIP
with `redistribute static metric 1`. r2 runs RIP on the link and
redistributes nothing.

Both routers have `no auto-summary` and enable RIP with
`network 198.51.100.0`. IOS takes the network of a `network` statement
under `router rip` as a classful network and runs RIP on every interface
with an address in it. 198.51.100.0/24 is class C, so the classful network
is exactly the link's subnet. Batfish runs RIP only on an interface whose
subnet equals the classful network, so a link in 10.0.0.0/8 with a /24
mask would be RIP-enabled on the devices but not in Batfish, and r2 would
be missing the RIP route for that reason instead of the one this lab is
for.

## What the devices do

r2 learns r1's static route over RIP:

- `R 192.0.2.0/24 [120/1] via 198.51.100.1, GigabitEthernet2`
  (`show/r2/show_ip_route.txt`).

The metric r2 installs is 1, the metric of the `redistribute` command.
When `redistribute static` is removed from r1, r2 has no RIP route.

## What Batfish does

batfish/batfish#10707: Batfish parses `redistribute static metric 1` under
`router rip` and drops it without a warning. Its RIP model advertises
only the subnets of RIP-enabled interfaces, so r2 has no route to
192.0.2.0/24. `test_main_rib_routes` on r2 fails because that route is
missing; see `validation/sickbay.yaml`.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

RIP has no sessions to wait for. `checks.yaml` checks that the link is up
on both routers and that r2 has 192.0.2.0/24, which r2 can only learn
over RIP from r1.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_rip_redistribute_static --collected-dir collected --snapshots-dir snapshots
```
