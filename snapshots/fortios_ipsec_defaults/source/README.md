# fortios_ipsec_defaults

Two FortiGate VMs (containerlab `fortinet_fortigate`, FortiOS 8.0.3) joined
by one link and a route-based IPsec tunnel whose phase-1 and phase-2
settings are left at the device's defaults. The lab records which values
FortiOS gives those settings when a configuration does not set them, and
that two FortiGates with only those defaults negotiate the tunnel. It is
for batfish/batfish#8817, the parsing and modeling of
`config vpn ipsec phase1-interface` and `phase2-interface`.

```text
  fgt1 port2 10.0.12.1/30 -------------- 10.0.12.2/30 port2 fgt2
  fgt1 lo1   10.0.1.1/24                         10.0.2.1/24 lo1 fgt2
  tunnel "to_peer" on fgt1  <====IPsec====>  tunnel "to_peer" on fgt2
```

Each FortiGate has:

- port2, the link to the other FortiGate;
- lo1, a loopback interface for the protected subnet;
- a phase-1 interface `"to_peer"` that sets only `interface`,
  `peertype any`, `net-device disable`, `remote-gw` and `psksecret`;
- a phase-2 interface `"to_peer"` that sets only `phase1name`;
- two firewall policies between lo1 and the tunnel. FortiOS does not
  negotiate a tunnel until a policy uses it;
- static route 1 to the peer's lo1 subnet with `set device` the tunnel
  and no gateway.

The pre-shared key in `configs/` is a lab-only value. `show` prints it as
`set psksecret *`, so the collected configs do not contain it.

## What the device does

### The defaults

`show full-configuration vpn ipsec phase1-interface` and
`show full-configuration vpn ipsec phase2-interface`, in `show/<node>/`,
list every setting with its value. The two FortiGates give the same
values (only `remote-gw` differs):

| phase 1          | value                                                                                            |
| ---------------- | ------------------------------------------------------------------------------------------------ |
| `type`           | `static`                                                                                         |
| `ike-version`    | `2`                                                                                              |
| `proposal`       | `aes128-sha256 aes256-sha256 aes128gcm-prfsha256 aes256gcm-prfsha384 chacha20poly1305-prfsha256` |
| `dhgrp`          | `20 21`                                                                                          |
| `keylife`        | `86400`                                                                                          |
| `authmethod`     | `psk`                                                                                            |
| `local-gw`       | `0.0.0.0`                                                                                        |
| `auto-negotiate` | `enable`                                                                                         |

| phase 2                          | value                                                              |
| -------------------------------- | ------------------------------------------------------------------ |
| `proposal`                       | `aes128-sha256 aes256-sha256 aes128gcm aes256gcm chacha20poly1305` |
| `pfs`                            | `enable`                                                           |
| `dhgrp`                          | `20 21`                                                            |
| `encapsulation`                  | `tunnel-mode`                                                      |
| `keylife-type`                   | `seconds`                                                          |
| `keylifeseconds`                 | `43200`                                                            |
| `src-addr-type`, `dst-addr-type` | `subnet`                                                           |
| `src-subnet`, `dst-subnet`       | `0.0.0.0 0.0.0.0`                                                  |
| `auto-negotiate`                 | `disable`                                                          |

### What `show` prints

`show`, the configuration Batfish reads (`configs/<node>/show.txt`), omits
most of these, but not all. For a phase-1 interface FortiOS 8.0.3 prints
`ike-version`, `proposal` and `dhgrp` at their defaults, and for a phase-2
interface `proposal` and `dhgrp`, though the startup configs do not set
them:

```text
config vpn ipsec phase1-interface
    edit "to_peer"
        set interface "port2"
        set ike-version 2
        set peertype any
        set net-device disable
        set proposal aes128-sha256 aes256-sha256 aes128gcm-prfsha256 aes256gcm-prfsha384 chacha20poly1305-prfsha256
        set dhgrp 20 21
        set remote-gw 10.0.12.2
        set psksecret *
    next
end
config vpn ipsec phase2-interface
    edit "to_peer"
        set phase1name "to_peer"
        set proposal aes128-sha256 aes256-sha256 aes128gcm aes256gcm chacha20poly1305
        set dhgrp 20 21
    next
end
```

`keylife`, `keylifeseconds`, `pfs`, `encapsulation`, `local-gw`,
`authmethod` and the phase-2 selectors are omitted at their defaults.
The phase-2 selector at its default is `0.0.0.0/0` to `0.0.0.0/0`.

### The tunnel

The two default sets negotiate: IKEv2, and the phase-2 SA comes up
without traffic though phase 2's `auto-negotiate` is `disable`.
`get vpn ipsec tunnel summary` lists the tunnel's one selector as up, and
`get router info routing-table all` lists each static route through the
tunnel, with the tunnel's remote-gw as its next hop:

```text
S       10.0.2.0/24 [10/0] via to_peer tunnel 10.0.12.2, ...
```

While the tunnel is down the route is not in the routing table (seen by
giving one FortiGate a different pre-shared key), so the checks, which
wait for both routes, also wait for the tunnel.

When the lab was built, `diagnose vpn ike gateway list` showed the IKE SA
as `aes128-sha256-ecp384` (the first phase-1 proposal and DH group 20)
and `get vpn ipsec tunnel details` showed the ESP SA as AES-CBC with
SHA-256 and a lifetime of 43200 seconds. These commands print the SA
keys, so they are not collected.

## Results

Batfish has the interfaces, including the tunnel interfaces. It reports
the lines of `config vpn ipsec phase1-interface` and `phase2-interface`
as unrecognized syntax and has each static route on the tunnel interface
with no next-hop IP, since the peer's address is in phase 1. Sickbayed:

- fgt1, fgt2 main RIB: next-hop IP of the route through the tunnel
  (batfish/batfish#8817).

## Build

```bash
PYTHONPATH=src python3 -m lab_builder deploy topology.clab.yml
PYTHONPATH=src python3 -m lab_builder health-check topology.clab.yml
PYTHONPATH=src python3 -m lab_builder validate topology.clab.yml --checks checks.yaml
PYTHONPATH=src python3 -m lab_builder collect topology.clab.yml --output-dir collected
PYTHONPATH=src python3 -m lab_builder build-snapshot topology.clab.yml \
  --name fortios_ipsec_defaults --collected-dir collected --snapshots-dir snapshots
```
