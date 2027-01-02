# sonic_interface_nat_zone

Two SONiC routers (containerlab `sonic-vm`, SONiC 202605, FRR 10.5.4)
joined by two links. On s1, config_db.json's `INTERFACE` entry for
Ethernet0 has `nat_zone: "1"`, a documented property of SONiC's interface
tables. The device accepts it (it is in CONFIG_DB and in APPL_DB's
`INTF_TABLE:Ethernet0`) and keeps the addresses of both links. Batfish
rejects the whole table and has neither.

s1's table:

```json
"INTERFACE": {
    "Ethernet0": {"nat_zone": "1"},
    "Ethernet0|192.168.12.0/31": {},
    "Ethernet4": {},
    "Ethernet4|192.168.12.2/31": {}
}
```

The lab is for batfish/batfish#11108: one entry with a property that
Batfish's parser does not know costs every address in the table,
Ethernet4's as well as Ethernet0's. It is the same fault as
batfish/batfish#11024 (`vrf_name`, lab `sonic_interface_vrf_name`), for
another property.

```text
          192.168.12.0/31  Ethernet0 (s1: nat_zone 1)
  s1 --------------------------------------------- s2
     ---------------------------------------------
          192.168.12.2/31  Ethernet4
  Loopback0 1.1.1.1/32            Loopback0 2.2.2.2/32
```

## What the device does

s1 keeps both addresses: `show ip interfaces` lists Ethernet0 with
192.168.12.0/31 and Ethernet4 with 192.168.12.2/31, and both connected
routes are in the default VRF with Loopback0's 1.1.1.1/32. s2 has no
`nat_zone`. `checks.yaml` checks each link's interfaces and connected
routes on both nodes.

The NAT feature stays disabled, as in the sonic-vm default config:
`nat_zone` is kept as configuration and does not change forwarding here.
No routing protocol runs: the routes that matter are the connected ones.

## What Batfish does

Batfish reports `Failed to deserialize INTERFACE: Unrecognized field
"nat_zone"` and drops s1's INTERFACE table, so s1's front-panel ports have
no address. `test_main_rib_routes` for s1 fails with both connected routes
device-only; `validation/sickbay.yaml` expects that failure and cites
batfish/batfish#11108. `test_interface_properties` does not compare a SONiC
port's addresses, so it passes.

## Startup configs

`configs/<node>.json` are full config_db files: the sonic-vm default
config with DEVICE_METADATA, INTERFACE and LOOPBACK_INTERFACE replaced.
SONiC renders `frr.conf` from config_db, so the `frr.conf` in the snapshot
is generated, not authored.

The link subnets avoid 10.0.0.0/24, which vrnetlab's QEMU user-mode
management network uses inside the VM.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml --timeout 600
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name sonic_interface_nat_zone --collected-dir collected --snapshots-dir snapshots
```
