# iosxe_bgp_remove_private_as_all_replace_as

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) in a line. r2 is a member of a BGP confederation (sub-AS 1,
confederation ID 64512) and has
`neighbor 4.0.0.3 remove-private-as all replace-as` toward r3, a peer
outside the confederation. The lab records what IOS does to the AS paths
it sends with that option.

Reference: batfish/batfish#9876. Batfish does not parse
`remove-private-as all replace-as` and sends the paths unchanged.

## Topology

```text
            3.0.0.0/8                        4.0.0.0/8
  r1 Gi2 ---------------- Gi2 r2 Gi3 ---------------- Gi2 r3
  AS 65004 (private)    sub-AS 1, confed 64512       AS 64515
```

r1's peers are both outside r2's confederation, so r1 and r3 both see r2
as AS 64512.

r1 originates two prefixes. Its outbound route-map prepends `200 65005`
to one of them, and IOS puts r1's own AS to the left of the prepended
ASNs:

| prefix          | path at r2        | r3 if private ASNs are replaced | r3 if they are removed | r3 if nothing is done   |
| --------------- | ----------------- | ------------------------------- | ---------------------- | ----------------------- |
| 100.0.0.0/8     | `65004`           | `64512 64512`                   | `64512`                | `64512 65004`           |
| 198.51.100.0/24 | `65004 200 65005` | `64512 64512 200 64512`         | `64512 200`            | `64512 65004 200 65005` |

The first prefix's path holds nothing but private ASNs. The second has
private ASNs on both sides of public AS 200, which is the case where
`all` matters.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF shows up in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

All three BGP sessions are expected up. `checks.yaml` checks them and
the two prefixes at r3.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_bgp_remove_private_as_all_replace_as --collected-dir collected --snapshots-dir snapshots
```

## Findings (IOS-XE 17.03.08a)

AS paths in r3's `show ip bgp all`:

| prefix          | r3                      |
| --------------- | ----------------------- |
| 100.0.0.0/8     | `64512 64512`           |
| 198.51.100.0/24 | `64512 64512 200 64512` |

IOS replaces each private ASN in the path with r2's AS as r3 sees it,
which is the confederation ID 64512 and not the sub-AS 1. Then it
prepends 64512 as usual. It does not shorten the path. Public AS 200
stays where it was.

The confederation ID 64512 and r3's AS 64515 are themselves private
ASNs. IOS still replaces the ASNs in the path, and the 64512 it puts in
is not removed again.

## Batfish

Batfish reports `neighbor 4.0.0.3 remove-private-as all replace-as` as
unrecognized syntax and sends the paths unchanged, so it predicts
`64512 65004` and `64512 65004 200 65005` at r3. r3's
`test_bgp_rib_routes` is an expected failure for batfish/batfish#9876.
