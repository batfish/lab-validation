# junos_chassis_fabric_redundancy_mode

Records what vJunos-router does with `chassis fabric redundancy-mode`
(`increased-bandwidth` or `redundant`), the statement that
batfish/batfish#10400 asks Batfish to use when computing the bandwidth of
redundant Ethernet (reth) interfaces.

On real MX routers the statement selects how the switch-fabric planes of
the control boards are used. vJunos-router has no switch fabric:
it accepts and commits the statement, but marks the block as ignored
("unsupported platform (vmx)"). It does not support reth interfaces at
all, since those need an SRX chassis cluster. So this lab cannot show
how reth bandwidth depends on the mode. What it records:

- the statement in both modes is accepted at commit and ignored by the
  platform;
- a reth member is rejected at commit;
- an aggregated Ethernet (ae0) bundle of two 1G members reports 2Gbps
  under either mode, and Batfish computes the same.

## Topology

r1 and r2 (both vJunos-router) bundle two links into ae0.

| Node | `chassis fabric redundancy-mode` | ae0 members        | ae0.0         | lo0.0           |
| ---- | -------------------------------- | ------------------ | ------------- | --------------- |
| r1   | `increased-bandwidth`            | ge-0/0/0, ge-0/0/1 | `10.0.0.0/31` | `10.255.0.1/32` |
| r2   | `redundant`                      | ge-0/0/0, ge-0/0/1 | `10.0.0.1/31` | `10.255.0.2/32` |

Each router has a static route to the other's loopback through ae0. No
routing protocol runs. `checks.yaml` waits for the members, ae0 and both
static routes, and holds the commit checks below.

## Results (vJunos-router 25.4R1.12)

`show version`: `Model: vmx`, `Junos: 25.4R1.12`.

| Observation                                                       | r1 (`increased-bandwidth`)                                                           | r2 (`redundant`) |
| ----------------------------------------------------------------- | ------------------------------------------------------------------------------------ | ---------------- |
| `commit` / `commit check` with the statement                      | succeeds                                                                             | succeeds         |
| `show configuration chassis`                                      | `## Warning: configuration block ignored: unsupported platform (vmx)` above `fabric` | same             |
| `show chassis fabric summary`                                     | `error: command is not valid on the vmx`                                             | same             |
| ae0 speed (`show interfaces`)                                     | `2Gbps`                                                                              | `2Gbps`          |
| ge-0/0/0, ge-0/0/1 speed                                          | `1000mbps`                                                                           | `1000mbps`       |
| `set interfaces ge-0/0/2 gigether-options redundant-parent reth0` | `Platform: gigether options parsing fails` at commit check                           | same             |
| `set chassis cluster ...`                                         | `syntax error`                                                                       | same             |

The same ae0 speed (2Gbps) was seen with no `chassis fabric` statement,
and after changing the mode on a running router and committing.

`show configuration | display set` keeps the ignored statement without
the warning, so the collected configs list
`set chassis fabric redundancy-mode ...` with nothing to say it has no
effect.

Each ae0 member also lists a unit `.0` of family `aenet`
(`ae-bundle-name ae0.0`), which binds the port to the bundle. Batfish does
not model that unit, and the interface validator does not report it as
missing.

### Batfish

Batfish parses `chassis fabric redundancy-mode` in either form without a
warning, and computes ae0's bandwidth as the sum of its active members,
2Gbps, as the device does. The lab's tests pass. Batfish computes a reth's
bandwidth as the smallest bandwidth among its active members, and does not
consider the fabric mode. This lab cannot check that against a device.

## Raw output

From r1 and r2 while the lab was running. Command lines start with
`===== >` (operational mode) or `===== #` (configuration mode).

```
===== >show configuration chassis
aggregated-devices {
    ethernet {
        device-count 1;
    }
}
##
## Warning: configuration block ignored: unsupported platform (vmx)
##
fabric {
    redundancy-mode {
        redundant;
    }
}
fpc 0 {
    pic 0 {
        number-of-ports 12;
    }
}

===== >show interfaces ae0 | match "Physical interface|Speed"
Physical interface: ae0, Enabled, Physical link is Up
  Link-level type: Ethernet, MTU: 1514, Speed: 2Gbps, BPDU Error: None, Ethernet-Switching Error: None, MAC-REWRITE Error: None, Loopback: Disabled, Source filtering: Disabled, Flow control: Disabled

===== >show chassis fabric summary
error: command is not valid on the vmx

===== #set interfaces ge-0/0/2 gigether-options redundant-parent reth0
===== #set interfaces reth0 redundant-ether-options redundancy-group 1
===== #set interfaces reth0 unit 0 family inet address 10.0.1.0/31
===== #commit check
[edit interfaces]
  'ge-0/0/2'
    Platform: gigether options parsing fails
[edit interfaces reth0]
  'unit 0'
    reth0 needs to be associated with a non-zero redundancy-group
error: configuration check-out failed
```

r1 printed the same with `increased-bandwidth;` in place of `redundant;`.
