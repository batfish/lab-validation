# fortios_bgp_prefix_list

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3)
between two FRR routers. r1 sends fgt eight prefixes over eBGP. fgt sends
its iBGP peer r2 the ones its outbound route map permits, with
next-hop-self.

```text
                 10.0.12.0/30                  10.0.23.0/30
  r1 eth1 ------------------ port2 fgt port3 ------------------ eth1 r2
  AS 65002          eBGP        AS 65001          iBGP          AS 65001
```

Route map TO-R2, outbound to r2:

1. deny PL-DENY: 198.51.100.0/24 exact
2. permit PL-PERMIT: 203.0.113.0/24 exact, and 10.80.0.0/16 le 24
3. deny everything else

r1 redistributes blackhole static routes for 10.10.10.0/24,
10.80.0.0/16, 10.80.1.0/24, 10.80.1.0/25, 198.51.100.0/24,
198.51.100.0/25, 203.0.113.0/24, and 203.0.113.0/25. On the device, r2
installs 10.80.0.0/16, 10.80.1.0/24, and 203.0.113.0/24, each via fgt.
r2 has no route to r1's link, so without next-hop-self it would install
none of them.

The lab covers batfish/batfish#10558.

## Build

```bash
# On the EC2 host, after ec2-launch.sh --images fortios:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_bgp_prefix_list --collected-dir collected --snapshots-dir snapshots
```

## Results

fgt's RIBs validate. Sickbayed:

- r2 receives none of the three routes in Batfish: the prefix-lists are
  not parsed, so route map rule 1 denies everything, and next-hop-self
  is not parsed (batfish/batfish#10558).
- r1's redistributed routes have weight 0 in Batfish and 32768 on the
  device (batfish/batfish#10606).
- FRR loopback bandwidth (batfish/lab-validation#43).
