# sonic_acl_bare_ip

One SONiC switch (containerlab `sonic-vm`, SONiC 202605) with an L3 ACL
whose rules give `SRC_IP` or `DST_IP` as an address with no prefix length,
for batfish/batfish#11032.

```text
  s1   ACL_TABLE DATAACL: type L3, stage ingress, ports [Ethernet0]

  rule      PRIORITY  PACKET_ACTION  match                  how it is configured
  RULE_10   30        DROP           SRC_IP 10.10.1.11      after boot (checks.yaml)
  RULE_20   20        DROP           DST_IP 10.10.2.11      after boot (checks.yaml)
  RULE_30   10        DROP           SRC_IP 10.10.1.13/32   configs/s1.json
  RULE_99   1         FORWARD        SRC_IP 0.0.0.0/0       configs/s1.json
```

## What the device does

- **Its YANG model refuses a bare address.** `sonic-acl.yang` types
  `SRC_IP` and `DST_IP` as `inet:ipv4-prefix` (the leaf's description
  says "address or prefix", but the pattern requires `/<length>`). The
  startup config is loaded with `config reload`, which validates
  config_db.json against the model. A startup config that holds RULE_10
  fails with `Unsatisfied pattern - "10.10.1.11" does not conform to`
  the pattern, and the node does not come up. The generic config updater
  (`config apply-patch`) validates the same way: the last check in
  checks.yaml runs an empty patch as a dry run, and it fails on the
  running config for this reason
  (`show/s1/echo_'[]'_|_sudo_config_apply-patch_--dry-run_dev_stdin.txt`).
- **`config load` and orchagent accept it.** `config load` is
  `sonic-cfggen ... --write-to-db`, which does not validate. So
  configs/s1.json holds the table and the rules with a prefix length, and
  the first check in checks.yaml writes RULE_10 and RULE_20 into
  CONFIG_DB that way after boot. Writing them again in a later round of
  checks changes nothing.
- **A bare address is a /32.** orchagent makes all four rules Active
  (`show/s1/show_acl_rule.txt`) and programs each one into ASIC_DB. The
  bare addresses get a host mask, the same as RULE_30's `/32`:
  `10.10.1.11&mask:255.255.255.255` and `10.10.2.11&mask:255.255.255.255`
  (`show/s1/sonic-db-dump_-n_ASIC_DB_-k_'SAI_OBJECT_TYPE_ACL_ENTRY'_-y.txt`).

`sonic-cfggen -d --print-data` prints the bare addresses as they were
written, so the config_db.json that Batfish gets has them.

## What is compared

sonic-vs does not apply ACLs to packets: a DROP rule on a port drops
nothing. So the verdicts in `validation/filter_matches.json` are not
from traffic. Each one is read from the ASIC_DB entries: the entry with
the highest `SAI_ACL_ENTRY_ATTR_PRIORITY` whose fields match the packet
decides it. Each case's `device` key names the entry. Packets from
10.10.1.12 and to 10.10.2.12 are next to the bare addresses, and the
device forwards them by RULE_99. `test_filter_matches` compares them with
Batfish's `testFilters` on DATAACL.

Batfish (batfish/batfish#11032) fails to deserialize the whole ACL_RULE
table when one rule has a bare address, with the warning `Failed to
deserialize ACL_RULE: ... Invalid prefix string: "10.10.1.11"`. DATAACL
then has no lines and denies every packet, so the three packets that the
device forwards are failures, in `validation/sickbay.yaml`.

Ethernet0 has no address and no link. An L3 ACL table binds to the port
all the same. sonic-vs reports an unlinked port as oper down, but its
kernel interface stays up, so an address on it would give a connected
route that Batfish, which takes the port as down, would not have.

There are no routing sessions, and the lab is ready when checks.yaml
passes.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml --timeout 600
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name sonic_acl_bare_ip --collected-dir collected --snapshots-dir snapshots
```
