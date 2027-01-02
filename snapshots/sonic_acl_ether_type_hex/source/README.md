# sonic_acl_ether_type_hex

One SONiC switch (containerlab `sonic-vm`, SONiC 202605) with an L3 ACL
whose rules give `ETHER_TYPE` in hex, the form `sonic-acl.yang` allows
(batfish/batfish#11031).

```text
  h1 eth1 10.1.1.10/24 ---- Ethernet0 10.1.1.1/24  s1
```

h1 is an FRR router used as a host. It only gives Ethernet0 a link, so that
the port the ACL is bound to is up.

## The ACL

`configs/s1.json` is the sonic-vm default config_db with DEVICE_METADATA,
INTERFACE and LOOPBACK_INTERFACE replaced, and with this table, of type L3,
bound to Ethernet0 at stage ingress:

| rule            | PRIORITY | PACKET_ACTION | match                                  |
| --------------- | -------- | ------------- | -------------------------------------- |
| `DROP_TCP_IPV6` | 30       | DROP          | `ETHER_TYPE "0x86DD"`, `IP_PROTOCOL 6` |
| `DROP_ICMP`     | 20       | DROP          | `ETHER_TYPE "0x0800"`, `IP_PROTOCOL 1` |
| `FORWARD_H1`    | 10       | FORWARD       | `SRC_IP 10.1.1.0/24`                   |

## What the device does

SONiC takes all three rules. `show acl rule` lists each of them as
`Active`, with the hex EtherTypes as written
(`show/s1/show_acl_rule.txt`). orchagent programs them into the ASIC with
the hex values read as numbers: `SAI_ACL_ENTRY_ATTR_FIELD_ETHER_TYPE` is
`2048&mask:0xffff` for DROP_ICMP and `34525&mask:0xffff` for DROP_TCP_IPV6
(`show/s1/sudo_sonic-db-dump_-n_ASIC_DB_-k_'SAI_OBJECT_TYPE_ACL_ENTRY'_-y.txt`).
`checks.yaml` requires both outputs before collection.

The virtual switch's data plane (sonic-vs) does not apply ACLs: a packet
from h1 that a programmed DROP rule matches is forwarded all the same. So
the lab takes what the ACL does to a packet from the rules the device
programmed, and not from a probe. In SAI, the matching entry of highest
priority decides:

- ICMP from 10.1.1.10 is IPv4 (EtherType 0x0800) with protocol 1, so
  DROP_ICMP drops it.
- TCP from 10.1.1.10 is not matched by DROP_TCP_IPV6, whose EtherType is
  IPv6's, or by DROP_ICMP, so FORWARD_H1 forwards it. So is UDP.

`validation/filter_matches.json` has these three packets for
`test_filter_matches`.

## What Batfish does

Batfish reads `ETHER_TYPE` as an integer. `"0x0800"` fails to
deserialize, and Batfish discards the whole ACL_RULE table with the warning
`Failed to deserialize ACL_RULE: Cannot deserialize value of type
java.lang.Integer from String "0x0800"`. FROM_H1 is then an ACL with no
lines, still bound to Ethernet0, and Batfish denies the TCP and UDP
packets, which the device forwards (`no-match`). The ICMP case matches the
device only because Batfish denies every packet. `validation/sickbay.yaml`
has the expected failure.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml --timeout 600
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name sonic_acl_ether_type_hex --collected-dir collected --snapshots-dir snapshots
```
