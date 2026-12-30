# iosxe_rip_default_metric

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) running RIP version 2, for batfish/batfish#936: `default-metric`
under `router rip` sets the metric of routes redistributed into RIP that
have no `metric` of their own.

```text
  r1 Gi2 (.1) ------ 198.51.100.0/24 ------ Gi2 (.2) r2
  Loopback0 203.0.113.1/24
  static 192.0.2.0/24 -> Null0
  default-metric 5
  redistribute static
  redistribute connected
```

r1 has a static route 192.0.2.0/24 to Null0 and a Loopback0 in
203.0.113.0/24, which is not in a RIP network. Under `router rip` it has
`default-metric 5`, `redistribute static` and `redistribute connected`,
neither with a `metric`. r2 runs RIP on the link and redistributes nothing.

Both routers have `no auto-summary` and enable RIP with
`network 198.51.100.0`. IOS takes the network of a `network` statement
under `router rip` as a classful network and runs RIP on every interface
with an address in it. 198.51.100.0/24 is class C, so the classful network
is exactly the link's subnet. Batfish runs RIP only on an interface whose
subnet equals the classful network, so a link in 10.0.0.0/8 with a /24
mask would be RIP-enabled on the devices but not in Batfish.

## What the devices do

r2 learns both of r1's redistributed networks over RIP
(`show/r2/show_ip_route.txt`):

- `R 192.0.2.0/24 [120/5] via 198.51.100.1, GigabitEthernet2`: the static
  route takes the default metric, 5.
- `R 203.0.113.0/24 [120/1] via 198.51.100.1, GigabitEthernet2`: the
  connected network does not; it has metric 1.

r1's `show ip protocols` (`show/r1/show_ip_protocols.txt`) prints
`Default redistribution metric is 5` and
`Redistributing: connected, static, rip`.

With `no default-metric` on r1, r2 installs 192.0.2.0/24 with metric 1;
with `default-metric 5` restored, metric 5 again. The metrics were the same
after the link was flapped, after `clear ip route *` on either router,
after RIP was removed from r2 and configured again, and after r1's
`redistribute` lines were removed and added back in the other order.

## What Batfish does

batfish/batfish#936: Batfish parses `default-metric` under `router rip`
and keeps nothing of it. batfish/batfish#10707: Batfish also drops all
redistribution into RIP, so r2 has neither 192.0.2.0/24 nor
203.0.113.0/24. `test_main_rib_routes` on r2 fails; see
`validation/sickbay.yaml`. When #10707 is fixed, the test shows #936 as a
wrong metric on 192.0.2.0/24.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; that VRF appears in the collected `show vrf` and
`show ip route vrf clab-mgmt`.

RIP has no sessions to wait for. `checks.yaml` checks that the link is up
on both routers and that r2 has both redistributed networks via r1, with
the metrics above, which r2 can only learn over RIP.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
    --name iosxe_rip_default_metric --collected-dir collected --snapshots-dir snapshots
```
