# fortios_rule_order

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3)
between two FRR routers, all eBGP. r1 sends fgt four prefixes. fgt sends
r2 the ones its outbound route map permits.

```text
                 10.0.12.0/30                  10.0.23.0/30
  r1 eth1 ------------------ port2 fgt port3 ------------------ eth1 r2
  AS 65002          eBGP        AS 65001          eBGP          AS 65003
```

Route map TO-R2, outbound to r2, with rules configured in the order 1,
3, 2:

- rule 1: permit ACL-ORDER
- rule 3: deny everything
- rule 2: permit ACL-203: 203.0.113.0/24 exact

Access-list ACL-ORDER, with rules configured in the order 2, 1:

- rule 2: permit 10.80.0.0/16 and longer
- rule 1: deny 10.80.1.0/24 exact

r1 redistributes blackhole static routes for 10.80.0.0/16,
10.80.1.0/24, 198.51.100.0/24, and 203.0.113.0/24. On the device, r2
installs 10.80.0.0/16 and 203.0.113.0/24. FortiOS applies route-map and
access-list rules in rule number order, not the order `show` lists
them: ACL-ORDER rule 1 denies 10.80.1.0/24 before rule 2 permits it,
and TO-R2 rule 2 permits 203.0.113.0/24 before rule 3 denies it.

After deploying, ACL-ORDER rule 1 and TO-R2 rule 2 were deleted and
added back on the device before collection. With them deleted, fgt
advertised 10.80.0.0/16 and 10.80.1.0/24 to r2; with them added back
after the higher-numbered rules, it advertised 10.80.0.0/16 and
203.0.113.0/24.

r2 is an eBGP peer so that the lab does not depend on next-hop-self,
which Batfish does not parse before batfish/batfish#10607.

The lab covers batfish/batfish#10608.

## Build

```bash
# On the EC2 host, after ec2-launch.sh --images fortios:
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_rule_order --collected-dir collected --snapshots-dir snapshots
```

## Results

fgt's and r2's RIBs validate. Before batfish/batfish#10609, Batfish
applied the rules in configuration order and gave r2 10.80.1.0/24
instead of 203.0.113.0/24 (batfish/batfish#10608). Sickbayed:

- r1's redistributed routes have weight 0 in Batfish and 32768 on the
  device (batfish/batfish#10606).
- FRR loopback bandwidth (batfish/lab-validation#43).
