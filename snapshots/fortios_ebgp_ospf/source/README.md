# fortios_ebgp_ospf

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3) and
two FRR routers. fgt peers eBGP with r1 and forms an OSPF adjacency with
r2.

```text
                 10.0.12.0/30                  10.0.13.0/30
  r1 eth1 ------------------ port2 fgt port3 ------------------ eth1 r2
  AS 65002          eBGP        AS 65001         OSPF area 0
  lo 10.255.0.2/32           loopback0 10.255.0.1/32          lo 10.255.0.3/32
```

fgt advertises to r1 its loopback with a BGP network statement and
192.0.2.0/24, a blackhole static route, by redistributing static routes.
It advertises its loopback to r2 by redistributing connected routes into
OSPF. Route maps on both redistributions keep the management default
route and subnet out. r1 advertises 198.51.100.0/24 over BGP; r2
advertises its loopback over OSPF.

## Startup configs

`configs/fgt.cfg` is FortiOS CLI, applied by vrnetlab after its own
bootstrap, which configures port1 for management (including a `config
ipv6` block), static route 9999 to the management gateway, and the admin
user. The image's data ports default to DHCP, so the config sets `set mode
static` before `set ip`. The VM runs unlicensed (`License Status:
Invalid`, model EVAL).

## Build

```bash
# On the EC2 host, after ec2-launch.sh --images fortios:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_ebgp_ospf --collected-dir collected --snapshots-dir snapshots
```

## Results

FortiosValidator does not validate routes. Sickbayed:

- fgt interfaces: a `config ipv6` block in an interface breaks Batfish's
  parsing of every later interface (batfish/batfish#6984).
- r1 has no route to 192.0.2.0/24: Batfish does not convert FortiOS BGP
  redistribution (batfish/batfish#10601).
- r2 has no route to fgt's loopback: Batfish does not model FortiOS OSPF
  (batfish/batfish#10600).
- FRR loopback bandwidth (batfish/lab-validation#43).
