# fortios_vdom_service_names

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3) in
multi-VDOM mode and one FRR router. Each of fgt's two VDOMs has a firewall
service object named `web`: a custom service in root and a service group
in vd2. FortiOS keeps services and service groups per VDOM and accepts
both. The lab is for batfish/batfish#10805, where Batfish fails to convert
such a config with `Multiple entries with same key: web=...ServiceGroup...
and web=...Service...`. It is the service counterpart of
`fortios_vdom_address_names` (batfish/batfish#6977).

```text
                 10.0.12.0/30                    10.0.13.0/30
  r1 eth1 ------------------ port2 fgt port3 ------------------ eth2 r1
                         (root)         (vd2)    eBGP 65002 -- 65001
```

- root: an admin VDOM. Custom service `web` (tcp/80), and a static route
  198.51.100.0/24 via r1.
- vd2: a traffic VDOM. Custom service `web-alt` (tcp/8080), a service
  group `web` whose member is `web-alt`, a loopback `lo-vd2`
  (10.255.2.1/32), and eBGP with r1 that advertises the loopback with a
  `network` statement.

Within one VDOM, FortiOS does not allow a custom service and a service
group to share a name. Creating the custom service `web` in vd2, where the
group exists, fails with `web is already used as a service group name`.
Across VDOMs it accepts them in either order: deleting root's `web` and
creating it again after vd2's group exists gives the same configuration.
The FortiGate also creates its default services (`ALL`, `HTTP`, ...) and
service groups (`Web Access`, ...) in each VDOM, so those names are in
both VDOMs as well.

## VDOMs on the evaluation license

The evaluation VM allows one traffic VDOM besides root, and only once root
is an admin VDOM, so `configs/fgt.cfg` first sets `vdom-type admin` in
root. An admin VDOM still takes interfaces, static routes and firewall
services. It has no firewall policies, so neither VDOM has a policy that
uses `web`; Batfish converts every service and service group, used or not,
and fails on the names alone.

## Startup config

fgt has no `startup-config` in the topology. Switching to multi-VDOM mode
asks to confirm and logs the admin out, and vrnetlab's startup config
waits on that prompt. `lab_builder deploy` pushes `configs/fgt.cfg` once
fgt's container is healthy, as `lab_builder push-config` does: it answers
the prompts, logs back in, and stops at the first line FortiOS rejects.

## Checks

lab_builder's FortiOS checks do not enter a VDOM, so `checks.yaml` checks
r1: its eBGP session with vd2 and the route 10.255.2.1/32 that vd2
advertises. vd2's BGP is the last part of `configs/fgt.cfg`, so these
pass only when FortiOS has accepted the whole config, both `web` objects
included. There is no BGP in root, so no session is down by design.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_vdom_service_names --collected-dir collected --snapshots-dir snapshots
```

## Results

The collected `configs/fgt/show.txt` has the custom service `web`
(`set tcp-portrange 80`) in root's `config firewall service custom` and
the service group `web` (`set member "web-alt"`) in vd2's `config
firewall service group`.

Batfish fails to convert fgt: `java.lang.IllegalArgumentException:
Multiple entries with same key: web=...ServiceGroup... and
web=...Service...` (batfish/batfish#10805). fgt is missing from Batfish,
so its configuration format, interface, main RIB and BGP RIB tests fail,
and r1's main RIB, BGP RIB and BGP session tests fail for want of the
session with vd2 and its route to 10.255.2.1/32. All seven are expected
failures in `validation/sickbay.yaml`. With vd2's group renamed, so that
it no longer shares root's service name, Batfish converts fgt.
