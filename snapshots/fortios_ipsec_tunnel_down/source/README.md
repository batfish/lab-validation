# fortios_ipsec_tunnel_down

Two FortiGate VMs (containerlab `fortinet_fortigate`, FortiOS 8.0.3) joined
by two links, with a route-based IKEv2 IPsec tunnel over each. One tunnel
cannot come up, and the lab records that FortiOS then leaves the static
route through it out of the routing table. It is for batfish/batfish#10706.

```text
  fgt1 port2 10.0.12.1/30 -------------- 10.0.12.2/30 port2 fgt2   tunnel "mismatched" (down)
  fgt1 port3 10.0.34.1/30 -------------- 10.0.34.2/30 port3 fgt2   tunnel "matched"    (up)
  fgt1 lo1 10.0.1.1/24, lo2 10.0.3.1/24          fgt2 lo1 10.0.2.1/24, lo2 10.0.4.1/24
```

Each FortiGate has:

- port2 and port3, the links to the other FortiGate;
- lo1 and lo2, loopback interfaces for the protected subnets;
- phase-1 interface `"mismatched"` over port2. Its one phase-1 proposal
  is `aes128-sha256` on fgt1 and `aes256-sha512` on fgt2, so the two ends
  have no proposal in common and IKE cannot complete;
- phase-1 interface `"matched"` over port3, with `proposal aes128-sha256`
  at both ends;
- for each, a phase-2 interface that sets only `phase1name`, and two
  firewall policies between the tunnel and a loopback (lo1 for
  `mismatched`, lo2 for `matched`). FortiOS does not negotiate a tunnel
  until a policy uses it;
- static route 1 to the peer's lo1 subnet with `set device "mismatched"`
  and static route 2 to the peer's lo2 subnet with `set device "matched"`,
  neither with a gateway.

The proposal mismatch is what keeps the tunnel down because it is visible
in the collected configuration. A pre-shared key mismatch would keep it
down as well, but `show` prints every key as `set psksecret *`, so a
mismatch of keys cannot be seen in what Batfish reads. The pre-shared key
in `source/configs/` is a lab-only value.

Tunnel `mismatched` stays down by design, and the routes through it are
not in the routing table, so `checks.yaml` has no check for them. Its
route checks are for the routes through `matched`, which also wait for IKE
to have run on both FortiGates.

## What the device does

`get vpn ipsec tunnel summary` (`show/<node>/`) lists `matched` with its
one selector up and `mismatched` with none up:

```text
'matched'  10.0.34.2:0  selectors(total,up): 1/1  ...
'mismatched'  10.0.12.2:0  selectors(total,up): 1/0  ...
```

`get router info routing-table all` lists the static route through
`matched`, with that tunnel's remote-gw as its next hop, and has no route
to the subnet behind `mismatched`:

```text
S       10.0.4.0/24 [10/0] via matched tunnel 10.0.34.2, ...
```

(fgt1; fgt2 has `10.0.3.0/24` via `matched` and no `10.0.1.0/24`.) The
route through the down tunnel is kept in the routing database, which
`get router info routing-table database` prints, but as inactive and not
selected:

```text
S       10.0.2.0/24 [10/0] via mismatched tunnel 10.0.12.2 inactive, ...
S    *> 10.0.4.0/24 [10/0] via matched tunnel 10.0.34.2, ...
```

`diagnose vpn ike gateway list` showed the `mismatched` gateway in state
`connecting` with no responder SPI, retrying, and never established. That
command prints the SA keys, so it is not collected.

The result was the same each time the lab was brought up from scratch,
after the links under both tunnels were shut on one FortiGate and brought
back one at a time, after `diagnose vpn ike gateway clear`, and after
traffic was sent into each tunnel. With its route inactive, traffic for
the far lo1 subnet follows the management default route out of port1, so
`get vpn ipsec tunnel summary` counts no packets on `mismatched`.

## Results

Batfish has the routes through `matched` as the device does. For
`mismatched`, `ipsecSessionStatus` reports `IKE_PHASE1_FAILED` in both
directions, but Batfish still has the static route through it in the main
RIB (`10.0.2.0/24` via interface `mismatched` ip `10.0.12.2` on fgt1,
`10.0.1.0/24` via `mismatched` ip `10.0.12.1` on fgt2), and a traceroute
from fgt1 lo1 to `10.0.2.1` ends in `NEIGHBOR_UNREACHABLE` on that tunnel.
Sickbayed:

- fgt1, fgt2 main RIB: the route through the tunnel that is down
  (batfish/batfish#10706).

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_ipsec_tunnel_down --collected-dir collected --snapshots-dir snapshots
```
