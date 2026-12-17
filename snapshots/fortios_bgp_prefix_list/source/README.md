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
2. permit PL-PERMIT, whose rules are configured in the order 1, 4, 3, 2:
   - rule 1: permit 203.0.113.0/24 exact
   - rule 4: permit 10.80.0.0/16 le 24
   - rule 3: permit 192.0.2.0/24 ge 25
   - rule 2: deny 10.80.1.0/24 exact
3. deny PL-ANY: `set prefix any`
4. permit everything else

r1 redistributes blackhole static routes for 10.10.10.0/24,
10.80.0.0/16, 10.80.1.0/24, 10.80.1.0/25, 192.0.2.0/24, 192.0.2.0/25,
198.51.100.0/24, 198.51.100.0/25, 203.0.113.0/24, and 203.0.113.0/25.
On the device, r2 installs 10.80.0.0/16, 192.0.2.0/25, and
203.0.113.0/24, each via fgt. r2 has no route to r1's link, so without
next-hop-self it would install none of them.

The device evaluates prefix-list rules in rule number order, not the
order `show` lists them: rule 2 denies 10.80.1.0/24 before rule 4 can
permit it. PL-ANY matches every route, so rule 4 of TO-R2 permits
nothing. Deleting TO-R2 rule 3 and adding it back after rule 4 still
left only the three routes, so route-map rules are also evaluated in
rule number order.

The lab covers batfish/batfish#10558.

## FortiOS CLI checks

FortiOS 8.0.3 rejects these prefix-list and route-map settings, so no
lab can contain them. Messages are from the CLI on fgt:

- A rule with ge or le not longer than the prefix, or ge greater than
  le, e.g. 172.16.0.0/16 with `set ge 8`, `set ge 16`, or `set le 16`,
  or `set ge 28` with `set le 26`. The rule is discarded at `next`:
  `Invalid prefix range -- make sure: len < ge-value <= le-value`.
  `set prefix any` with `set le 24` is rejected the same way, while
  0.0.0.0 0.0.0.0 with ge 8 and le 24 is accepted.
- `set ge 33`: `The ge value 33 must be in the range of 0-32.` The rule
  is kept without ge.
- A prefix-list with the same name as an access-list, or an access-list
  with the same name as a prefix-list:
  `access-list name and prefix-list name can not be same`.
- `set match-ip-address` naming no access-list or prefix-list:
  `entry not found in datasource`. The rule is kept without a match, so
  it matches every route.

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
  is not parsed (batfish/batfish#10558). r2 validates with
  batfish/batfish#10607.
- r1's redistributed routes have weight 0 in Batfish and 32768 on the
  device (batfish/batfish#10606).
- FRR loopback bandwidth (batfish/lab-validation#43).
