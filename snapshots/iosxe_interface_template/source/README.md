# iosxe_interface_template

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) for IOS-XE interface templates (batfish/batfish#5858).

```text
               10.0.12.0/24  GigabitEthernet2
  r1 ------------------------------------------- r2
  Gi2 in VRF BLUE, from template TPL-BLUE        Gi2 in the default VRF
  Loopback0 10.255.0.1/32                        Loopback0 10.255.0.2/32
```

An interface template (`template <name>`) holds interface commands. An
interface that has `source template <name>` inherits them, along with
whatever it configures itself. `show running-config interface` lists
only the interface's own lines and the `source template` line; `show
derived-config interface` lists the merged result.

r1 defines the template `TPL-BLUE` with two lines:

```text
template TPL-BLUE
 description in VRF BLUE from template TPL-BLUE
 ip vrf forwarding BLUE
```

and GigabitEthernet2 has no VRF of its own:

```text
interface GigabitEthernet2
 ip address 10.0.12.1 255.255.255.0
 source template TPL-BLUE
```

The device puts GigabitEthernet2 in VRF `BLUE`:

- `show vrf` lists Gi2 under `BLUE`;
- `show ip route vrf BLUE` holds the connected 10.0.12.0/24, the local
  10.0.12.1/32 and the static route `ip route vrf BLUE 10.255.0.2
255.255.255.255 10.0.12.2`, which resolves through Gi2;
- the global table holds only Loopback0's 10.255.0.1/32;
- `show interfaces GigabitEthernet2` shows the description from the
  template.

Flapping the link at either end and `clear ip route *` leave the same
tables.

On the CSR1000v a template accepts only some interface commands
(`description`, `ip vrf forwarding`, `load-interval`, `carrier-delay`,
`service-policy`, the access-session commands, and a few more). It does
not accept `ip address` or `switchport`, so the switch examples in the
issue cannot be reproduced on this image. The VRF is the template
setting that changes what the lab tests compare (the RIB), so the lab
uses it. Joining a VRF clears an interface's address, so the startup
config gives `source template` before `ip address`.

r2 is a plain peer: it answers on Gi2 and has a static route to r1's
loopback, which is in r1's global table and so not reachable through
Gi2. The route is there only to give r2 a route beyond its connected
ones.

## Batfish

Batfish reads the `template` stanza and the `source template` line
without a parse warning, but does not apply the template to the
interface. It keeps r1's GigabitEthernet2 in the default VRF with no
description, so it has 10.0.12.0/24 and 10.0.12.1/32 in the default VRF
and nothing in BLUE: the static route to 10.255.0.2/32 has no connected
next hop there. `validation/sickbay.yaml` marks `test_main_rib_routes`
on r1 as an expected failure for batfish/batfish#5858.

The interface test (`test_interface_properties`) passes: it compares
state, bandwidth, speed and addresses, and not the VRF or the
description.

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
  --name iosxe_interface_template --collected-dir collected --snapshots-dir snapshots
```
