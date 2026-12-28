# eos_static_route_interface_next_hop

Arista cEOS lab for a fully specified static route: one that names both the
outgoing interface and the next-hop IP, plus a `name`, in a non-default VRF
called `MGMT`, out an SVI. The configuration is the one from
batfish/batfish#8610.

## Topology

```
sw                                          fw
  vrf MGMT: Vlan123 1.2.3.5/30
  Et1 switchport access vlan 123  ------  Et1 1.2.3.6/30
  Et2 10.0.0.1/30 (default vrf)   ------  Et2 10.0.0.2/30
```

`sw` is the device under test:

```
ip route vrf MGMT 0.0.0.0/0 Vlan123 1.2.3.6 name Default-via-Palo-FW
ip route 10.99.0.0/24 Ethernet2 10.0.0.2 name Via-Eth2
```

The second route is a control case: also fully specified and named, but in
the default VRF, out a routed port. `fw` only owns the next hops.
Ethernet1 on `sw` is an access port in VLAN 123, so Vlan123 is up.

## What the device does

cEOS 4.36.0.1F installs both routes. In vrf `MGMT`, `0.0.0.0/0` goes via
1.2.3.6 on Vlan123, next to the connected 1.2.3.4/30. In the default VRF,
`10.99.0.0/24` goes via 10.0.0.2 on Ethernet2. On EOS, `MGMT` is just a VRF
name. The routes are withdrawn while the outgoing interface is down, and
they come back when it is up again.

## What Batfish does

Batfish parses both routes. It then treats any interface in a VRF whose
name starts with `mgmt` or `management` (case-insensitive) as a management
interface and deactivates it ("Ignored management interface"). So Vlan123
is inactive and vrf `MGMT` has neither its connected route nor the static
default. The control route in the default VRF, with the same fully specified
syntax, matches the device. `test_main_rib_routes` for `sw` is an expected
failure for batfish/batfish#10703.

All the sessions and routes the lab needs are covered by `checks.yaml`.
There is no routing protocol, and no session is down by design.
