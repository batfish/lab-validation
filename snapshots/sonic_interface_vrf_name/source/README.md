# sonic_interface_vrf_name

Two SONiC routers (containerlab `sonic-vm`, SONiC 202605, FRR 10.5.4)
joined by two links. On s1, config_db.json's `INTERFACE` entry for
Ethernet0 has `vrf_name`, a documented property of SONiC's interface
tables, which puts Ethernet0 in the VRF `Vrf1`. The device keeps the
addresses of both links. Batfish rejects the whole table and has neither.

s1's table:

```json
"INTERFACE": {
    "Ethernet0": {"vrf_name": "Vrf1"},
    "Ethernet0|192.168.12.0/31": {},
    "Ethernet4": {},
    "Ethernet4|192.168.12.2/31": {}
}
```

The lab is for batfish/batfish#11024: one entry with `vrf_name` costs
every address in the table, Ethernet4's as well as Ethernet0's. Batfish
also does not model the `VRF` table (batfish/batfish#11082), which
Ethernet0's route in `Vrf1` needs too.

```text
          192.168.12.0/31  Ethernet0 (s1: Vrf1)
  s1 --------------------------------------------- s2
     ---------------------------------------------
          192.168.12.2/31  Ethernet4
  Loopback0 1.1.1.1/32            Loopback0 2.2.2.2/32
```

## What the device does

s1 keeps both addresses. Ethernet0 is in Vrf1 with
192.168.12.0/31, and its connected route is in Vrf1 only; Ethernet4's
192.168.12.2/31 and Loopback0's 1.1.1.1/32 are connected routes of the
default VRF. s2 has no VRF: both of its links and their connected routes
are in the default VRF. `checks.yaml` checks each of these, and that
192.168.12.0/31 is not in s1's default VRF.

No routing protocol runs: the routes that matter are the connected ones.

## Startup configs

`configs/<node>.json` are full config_db files: the sonic-vm default
config with DEVICE_METADATA, INTERFACE and LOOPBACK_INTERFACE replaced,
and on s1 a `VRF` table with `Vrf1`. SONiC renders `frr.conf` from
config_db, so the `frr.conf` in the snapshot is generated, not authored
(it has an empty `vrf Vrf1` stanza).

The link subnets avoid 10.0.0.0/24, which vrnetlab's QEMU user-mode
management network uses inside the VM.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml --timeout 600
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name sonic_interface_vrf_name --collected-dir collected --snapshots-dir snapshots
```
