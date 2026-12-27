# fortios_proxy_arp

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3) and
two FRR routers, h2 and h3. Each has an iBGP session (AS 65000) with the
FortiGate's loopback0, 10.255.0.1, which the FortiGate sources from
loopback0.

```text
                 10.0.2.0/24                    10.0.3.0/24
  h2 eth1 ------------------ port2 fgt port3 ------------------ eth1 h3
                             loopback0 10.255.0.1/32
```

- h2 has no gateway: it reaches 10.255.0.1 by `ip route 10.255.0.1/32
eth1`, an interface-only static route, so it ARPs for 10.255.0.1
  itself on its link to the FortiGate.
- h3 reaches 10.255.0.1 through the FortiGate's address on its link,
  `ip route 10.255.0.1/32 10.0.3.1`.

The lab is for batfish/batfish#8943, where a host with no gateway,
directly connected to a FortiGate, could not reach anything through it in
Batfish (NEIGHBOR_UNREACHABLE), while a host behind a router could.

On the device, with no proxy ARP configured, the FortiGate does not
answer h2's ARP requests on port2 for 10.255.0.1, its own loopback
address. h2's session with the FortiGate never comes up (Active on h2,
Connect on fgt), and neither side learns the other's prefix. h3's session
is Established: fgt has 203.0.113.0/24 from h3, and h3 has 192.0.2.0/24
from fgt. Batfish matches the device here.

The host files attached to the issue have no `gateway`, so their hosts
also ARP for off-subnet destinations.

The h2 session stays down by design and has no check in `checks.yaml`.

Both hosts set `update-source` to their link address. Linux picks that
source anyway; the setting gives Batfish the session's local address,
which it does not infer for a peer that is not on a connected subnet.

The evaluation VM does not forward traffic between its ports (its license
is invalid), so the lab uses sessions that end on the FortiGate itself
rather than traffic through it.

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_proxy_arp --collected-dir collected --snapshots-dir snapshots
```
