# iosxe_bgp_remove_private_as

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) in a line. dut (AS 100) has plain
`neighbor 10.0.2.3 remove-private-as`, with no `all`, toward n2
(AS 300). The lab records which private ASNs IOS removes from the paths
it sends.

Cisco's document "Removing Private Autonomous System Numbers in BGP"
(13756) says that the plain form removes private ASNs only when the
AS_PATH holds nothing but private ASNs. When the path holds both private
and public ASNs, it removes none. `remove-private-as all` is the form
that removes private ASNs from every path.

Reference: batfish/batfish#10618. Batfish treats plain
`remove-private-as` as `remove-private-as all`.

## Topology

```text
            10.0.1.0/24                       10.0.2.0/24
  n1 Gi2 ---------------- Gi2 dut Gi3 ---------------- Gi2 n2
  AS 64512 (private)          AS 100                   AS 300
```

n1 originates three Loopback subnets. Its outbound route-map `TO-DUT`
prepends public AS 200 to one prefix and `200 64513` to another. IOS puts
its own AS to the left of the prepended ASNs.

| prefix          | path at dut       | n2, if only all-private paths are stripped | n2, if all private ASNs are stripped |
| --------------- | ----------------- | ------------------------------------------ | ------------------------------------ |
| 198.51.100.0/24 | `64512`           | `100`                                      | `100`                                |
| 192.0.2.0/24    | `64512 200`       | `100 64512 200`                            | `100 200`                            |
| 203.0.113.0/24  | `64512 200 64513` | `100 64512 200 64513`                      | `100 200`                            |

198.51.100.0/24 is the control: plain `remove-private-as` is in effect
and strips an all-private path. The other two rows tell the two readings
apart. One has a private ASN only to the left of the public ASN; the
other has private ASNs on both sides of it.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user, enables RESTCONF and NETCONF, and puts
GigabitEthernet1 in the `clab-mgmt` VRF. That VRF shows up in the
collected `show vrf` and `show ip route vrf clab-mgmt`.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name iosxe_bgp_remove_private_as --collected-dir collected --snapshots-dir snapshots
```

## Findings (IOS-XE 17.03.08a)

AS paths in n2's `show ip bgp all`:

| prefix          | n2                    |
| --------------- | --------------------- |
| 198.51.100.0/24 | `100`                 |
| 192.0.2.0/24    | `100 64512 200`       |
| 203.0.113.0/24  | `100 64512 200 64513` |

Plain `remove-private-as` strips an all-private path. It leaves a path
that also holds a public ASN unchanged, whether the private ASNs sit to
the left of the public ASN or on both sides of it. This is what Cisco
documents.

After boot, n1 holds its `network` routes as valid but not best (next
hop `0.0.0.0 (inaccessible)`) until the BGP scanner runs, about a minute
after the sessions come up. Until then n2 has no routes and the
`route_exists` checks fail. Wait for the scanner before running
`validate`.

## Batfish

Batfish parses `remove-private-as` and `remove-private-as all` into one
setting and removes every private ASN, so it predicts `100 200` at n2
for 192.0.2.0/24 and 203.0.113.0/24. n2's `test_bgp_rib_routes` is an
expected failure for batfish/batfish#10618.
