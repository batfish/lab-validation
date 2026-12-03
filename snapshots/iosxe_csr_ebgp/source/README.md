# iosxe_csr_ebgp

Two Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) joined by one link that runs OSPF area 0 and level-2 IS-IS.
The routers peer eBGP over the link addresses and each advertises a
192.168.N.0/24 Loopback1 subnet. Each has a VRF `tenant` holding one
loopback.

```text
          10.0.12.0/24  GigabitEthernet2
  r1 -------------------------------------- r2
  AS 65001                                  AS 65002
  Loopback0 10.255.0.1/32       Loopback0 10.255.0.2/32
```

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF appears in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Build

```bash
# On the EC2 host, after ec2-launch.sh --images csr1000v:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_csr_ebgp --collected-dir collected --snapshots-dir snapshots
```

## Results

All lab tests pass on both nodes.
