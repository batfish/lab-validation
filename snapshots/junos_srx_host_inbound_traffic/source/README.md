# junos_srx_host_inbound_traffic

What a vSRX 3.0 (Junos 21.3R1.9) does with traffic addressed to itself
when the interface's security zone restricts it with
`host-inbound-traffic` (batfish/batfish#10630). The zone's
`system-services` list the services the device answers on the zone's
interfaces. Everything else addressed to the device is dropped silently,
including a TCP connect to a port that the device listens on.

```text
  c1 10.1.1.10 ---- ge-0/0/0 10.1.1.1  srx1  10.1.2.1 ge-0/0/1 ---- c2 10.1.2.10
                    zone trust               zone mgmt
                    (ping only)              (ssh only)
```

srx1's zones:

    set security zones security-zone trust host-inbound-traffic system-services ping
    set security zones security-zone trust interfaces ge-0/0/0.0
    set security zones security-zone mgmt host-inbound-traffic system-services ssh
    set security zones security-zone mgmt interfaces ge-0/0/1.0

srx1 runs SSH and HTTPS web management (`system services ssh`,
`system services web-management https`) and listens on TCP 22 and 443
on all addresses, so any port it does not answer on is dropped by the zone
alone. It has no security policy and no routing protocol. c1 and c2 are FRR
nodes used as hosts, each probing only the address of the srx1 port it is
on, with `ping -c 3 -W 1` and busybox `nc -zv -w 3` (a TCP connect).

## What the device does

| from       | to       | ping      | TCP 22 (SSH) | TCP 443 (HTTPS) |
| ---------- | -------- | --------- | ------------ | --------------- |
| c1 (trust) | 10.1.1.1 | answered  | timed out    | timed out       |
| c2 (mgmt)  | 10.1.2.1 | no answer | open         | timed out       |

Each cell is a file under `show/c1/` or `show/c2/` named after its command,
for instance `show/c1/nc_-zv_-w_3_10.1.1.1_22.txt`. What srx1 listens on
is `show/srx1/show_system_connections_inet.txt`, and its zones as it
reads them `show/srx1/show_security_zones_detail.txt`.

`show/connectivity.yaml` records the six results, and
`test_connectivity_matrix` compares each with the outcome of Batfish's
bidirectional traceroute from the host. Batfish must deny the four that the
device drops and accept the two that it answers.

Traffic from one zone to the address of the other zone's port is not in
the lab. srx1 drops it whatever the service, since it has no policy
between the zones, and that is not the behavior this lab is about.

`checks.yaml` checks that both srx1 ports are up, that srx1 listens on 22
and 443, and each of the six results in the table. Its `collect` list
records the six probes, `show system connections inet` and
`show security zones detail`. No session or route is needed.

## Build

Built with `lab_builder` (see `infra/README.md`). srx1 takes about three
minutes to boot.
