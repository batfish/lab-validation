# fortios_ipsec_static

Two FortiGate VMs (containerlab `fortinet_fortigate`, FortiOS 8.0.3) joined
by a route-based IKEv2 IPsec tunnel over port2, with a static route on each
to the other's loopback subnet through the tunnel. The lab covers the VPN
configuration in batfish/batfish#8817: `config vpn ipsec phase1-interface`
and `phase2-interface` (with `localid-type auto`, `encapsulation
tunnel-mode` and `dst-subnet`), a tunnel named after its peer's address as
the FortiOS VPN wizard names them (`edit "192.0.2.1"` in the issue), a
zone with `set interface`, and quoted aliases, descriptions and service
lists.

```text
  fgt1 port2 10.0.12.1/30 -------------- 10.0.12.2/30 port2 fgt2
  fgt1 lo1   10.2.0.1/27                        10.1.0.1/27 lo1 fgt2
  tunnel "10.0.12.2" on fgt1  <====IPsec====>  tunnel "10.0.12.1" on fgt2
```

Each FortiGate has:

- port2 with a quoted alias and description, the only member of zone
  `"INTERNET"`;
- lo1, a loopback interface for the protected subnet;
- a phase-1 interface named after the peer's port2 address, and a
  phase-2 selector from its own lo1 subnet to the peer's;
- two firewall policies between lo1 and the tunnel. FortiOS does not
  negotiate a tunnel until a policy uses it ("ignoring request to
  establish IPsec SA, no policy configured");
- static route 10 to the peer's lo1 subnet with `set device` the tunnel
  and no gateway.

The pre-shared key in `configs/` is a lab-only value. `show` prints it as
`set psksecret *`, so the collected configs do not contain it.

## What the device does

With the tunnel up, `get router info routing-table all` lists the static
route through the tunnel with the tunnel's remote-gw as its next hop:

```text
S       10.1.0.0/27 [10/0] via 10.0.12.2 tunnel 10.0.12.2, ...
```

While the tunnel is down the route is not in the routing table. The checks
wait for both routes, so they also wait for the tunnel.

`show` omits settings at their default, so `localid-type auto` and
`encapsulation tunnel-mode` from the startup config are not in the
collected configs.

## Results

Batfish has the interfaces, including the tunnel interfaces, and the zone.
It reports every line of `config vpn ipsec phase1-interface` and
`phase2-interface` as unrecognized syntax. It has each static route on the
tunnel interface but with no next-hop IP, since the peer's address is
in phase 1. Sickbayed:

- fgt1, fgt2 main RIB: next-hop IP of the route through the tunnel
  (batfish/batfish#8817).

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_ipsec_static --collected-dir collected --snapshots-dir snapshots
```
