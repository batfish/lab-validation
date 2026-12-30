# fortios_vdom_address_names

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3) in
multi-VDOM mode and one FRR router. Each of fgt's two VDOMs has a firewall
object named `pool.ntp.org`: an address in root and an address group in
vd2. FortiOS keeps firewall objects per VDOM and accepts both. The lab is
for batfish/batfish#6977, where Batfish fails to convert such a config with
`Multiple entries with same key: pool.ntp.org=...Addrgrp... and
pool.ntp.org=...Address...`.

```text
                 10.0.12.0/30                    10.0.13.0/30
  r1 eth1 ------------------ port2 fgt port3 ------------------ eth2 r1
                         (root)         (vd2)    eBGP 65002 -- 65001
```

- root: an admin VDOM. Address `pool.ntp.org` (192.0.2.1/32), and a static
  route 198.51.100.0/24 via r1.
- vd2: a traffic VDOM. Addresses `2.nz.pool.ntp.org` and
  `3.nz.pool.ntp.org`, an address group `pool.ntp.org` of the two, a
  loopback `lo-vd2` (10.255.2.1/32), and eBGP with r1 that advertises the
  loopback with a `network` statement.

Within one VDOM, FortiOS does not allow an address and an address group to
share a name. Creating the address `pool.ntp.org` in vd2, where the group
exists, fails with `Name 'pool.ntp.org' conflict: 'address group' and
'address' cannot be the same name.` Across VDOMs it accepts them in either
order. The FortiGate also creates its default objects (`all`, `none`,
`G Suite`, ...) in each VDOM, so those names are in both VDOMs as well.

## VDOMs on the evaluation license

The evaluation VM allows one traffic VDOM. `config vdom` / `edit vd2`
fails with "This VM license only supports one traffic vdom, please set
root vdom type to admin to create second vdom." So `configs/fgt.cfg` first
makes root an admin VDOM (`config system settings` / `set vdom-type
admin` in root), which FortiOS asks to confirm. An admin VDOM still takes
interfaces, static routes and firewall addresses. A third VDOM cannot be
created.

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
pass only when FortiOS has accepted the whole config, both `pool.ntp.org`
objects included. There is no BGP in root, so no session is down by design.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_vdom_address_names --collected-dir collected --snapshots-dir snapshots
```

## Results

The collected `configs/fgt/show.txt` has the address `pool.ntp.org` in
root (`config vdom` / `edit root`, `config firewall address`) and the
address group `pool.ntp.org` in vd2 (`config vdom` / `edit vd2`, `config
firewall addrgrp`).

Batfish fails to convert fgt: `java.lang.IllegalArgumentException:
Multiple entries with same key: pool.ntp.org=...Addrgrp... and
pool.ntp.org=...Address...` (batfish/batfish#6977). fgt is missing from
Batfish, so its configuration format, interface, main RIB and BGP RIB
tests fail, and r1's main RIB and BGP RIB tests fail for want of the
route to 10.255.2.1/32. All six are expected failures in
`validation/sickbay.yaml`. With vd2's group renamed, so that it no longer
shares root's address name, Batfish converts fgt and passes every test of
this lab.
