# junos_static_arp_no_publish

What vJunos-router 25.4R1.12 does with a static ARP entry that has no
`publish` (batfish/batfish#10818). Such an entry is a neighbor entry for
the router's own use. The router does not answer ARP requests for the
address, so another device on the LAN does not send it traffic for that
address.

```text
                 10.1.0.0/24, ge-0/0/0 on each router
  r1 10.1.0.1 ------+
  r2 10.1.0.2 ------+--- sw (Linux bridge), itself the host 10.1.0.5,
                         MAC 00:00:5e:00:53:05
```

r1 has two static ARP entries on ge-0/0/0, neither with `publish`:

    set interfaces ge-0/0/0 unit 0 family inet address 10.1.0.1/24 arp 10.1.0.5 mac 00:00:5e:00:53:05
    set interfaces ge-0/0/0 unit 0 family inet address 10.1.0.1/24 arp 10.1.0.6 mac 00:00:5e:00:53:06

10.1.0.5 is the LAN's host, the bridge `sw`, with that MAC address.
No device has 10.1.0.6. r1's input filter `FROM-LAN` on ge-0/0/0 counts
and discards every packet to 10.1.0.5 that reaches r1, so a packet from
r2 to 10.1.0.5 that r1 took would be lost and counted. r2 has no static
ARP entry. Neither router runs a routing protocol.

`sw` is a Linux node that bridges the two router ports and holds
10.1.0.5. It has no configuration in the snapshot. Batfish does not model
it, and since the snapshot's only links are to it, the snapshot has no
layer-1 topology.

The LAN is not 10.0.0.0/24 because vrnetlab puts each vJunos node's
management interface (fxp0) in that subnet.

## What the devices do

- r1 lists both entries with flag `permanent`, not `permanent published`
  (`show/r1/show_arp_no-resolve_|_display_json.txt`).
- r2's ping to 10.1.0.5 is answered (`show/r2/ping_10.1.0.5_count_3_rapid.txt`).
  r2 resolved 10.1.0.5 to the host's MAC address, 00:00:5e:00:53:05
  (`show/r2/show_arp_no-resolve_|_display_json.txt`), and r1's filter
  counted no packet to 10.1.0.5
  (`show/r1/show_firewall_filter_FROM-LAN_|_display_json.txt`).
- r2's ping to 10.1.0.6 gets no answer, and r2 has no ARP entry for
  10.1.0.6 (`show/r2/ping_10.1.0.6_count_3_rapid.txt`). r1 did not answer
  ARP for it.

`show/connectivity.yaml` records r2's ping to 10.1.0.5 as a success.
Batfish's traceroute for it is compared by `test_connectivity_matrix`.
If Batfish had r1 answer ARP for 10.1.0.5, its trace would enter r1 and
be discarded by `FROM-LAN` (DENIED_IN). The ping to 10.1.0.6 is not in
the matrix: no device answers for it, and Batfish models an unanswered
address in a connected subnet as delivered to the subnet.

`checks.yaml` checks that both LAN ports are up, that r1's entries are
not published, that r2's ping to 10.1.0.5 is answered and its ping to
10.1.0.6 is not, that r2's ARP entry for 10.1.0.5 is the host's MAC
address and that it has none for 10.1.0.6, and that r1's filter counted
no packet to 10.1.0.5. Its `collect` list records r2's two pings and
r1's filter counter.

## Build

Built with `lab_builder` (see `infra/README.md`).
