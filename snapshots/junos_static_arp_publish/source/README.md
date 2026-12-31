# junos_static_arp_publish

What vJunos-router 25.4R1.12 does with a static ARP entry that has
`publish` (batfish/batfish#10876). With `publish` the router answers ARP
requests for the entry's address, and its answer carries the MAC address
of the entry, which need not be the router's own. A neighbor that takes
the answer sends its packets for the address to that MAC address: they
do not reach the router unless the MAC address is the router's.

```text
                 10.1.0.0/24, ge-0/0/0 on each router
  r1 10.1.0.1 ------+
  r2 10.1.0.2 ------+--- sw (Linux bridge), itself the host 10.1.0.5,
                         MAC 00:00:5e:00:53:05
```

r1 has two static ARP entries on ge-0/0/0, both with `publish`:

    set interfaces ge-0/0/0 unit 0 family inet address 10.1.0.1/24 arp 10.1.0.5 mac 00:00:5e:00:53:05 publish
    set interfaces ge-0/0/0 unit 0 family inet address 10.1.0.1/24 arp 10.1.0.6 mac 00:00:5e:00:53:06 publish

10.1.0.5 is the LAN's host, the bridge `sw`, with that MAC address.
No device has 10.1.0.6 or the MAC address 00:00:5e:00:53:06. r1's input
filter `FROM-LAN` on ge-0/0/0 counts and discards every packet to
10.1.0.5 that reaches r1 (term `TO-HOST`), so a packet from r2 to
10.1.0.5 that r1 took would be lost and counted. It counts and accepts
every packet to 10.1.0.6 that reaches r1 (term `TO-UNUSED`). r2 has no
static ARP entry. Neither router runs a routing protocol.

This is the lab `junos_static_arp_no_publish` with `publish` added to
both entries and the term `TO-UNUSED` added to the filter.

`sw` is a Linux node that bridges the two router ports and holds
10.1.0.5. It has no configuration in the snapshot. Batfish does not model
it, and since the snapshot's only links are to it, the snapshot has no
layer-1 topology.

r1 sends its ARP replies for a published entry from the entry's MAC
address. For 10.1.0.5 that is `sw`'s own address, which the bridge holds
as a permanent local entry, so it does not learn it on r1's port (the
kernel logs "received packet on eth1 with own address as source
address") and keeps delivering r2's packets to 10.1.0.5 to itself.
The bridge does learn 00:00:5e:00:53:06 on r1's port, so r2's packets to
10.1.0.6 are forwarded to r1, which drops them before its filter: their
destination MAC address is not r1's.

The LAN is not 10.0.0.0/24 because vrnetlab puts each vJunos node's
management interface (fxp0) in that subnet.

## What the devices do

- r1 lists both entries with flags `permanent published`
  (`show/r1/show_arp_no-resolve_|_display_json.txt`).
- r2 resolved 10.1.0.5 to 00:00:5e:00:53:05, the host's MAC address, and
  10.1.0.6 to 00:00:5e:00:53:06, the MAC address of r1's entry; neither
  is r1's (`show/r2/show_arp_no-resolve_|_display_json.txt`).
- r2's ping to 10.1.0.5 is answered by the host
  (`show/r2/ping_10.1.0.5_count_3_rapid.txt`), and r2's ping to 10.1.0.6
  gets no answer (`show/r2/ping_10.1.0.6_count_3_rapid.txt`).
- r1's filter counted no packet to 10.1.0.5 and none to 10.1.0.6
  (`show/r1/show_firewall_filter_FROM-LAN_|_display_json.txt`): r1
  received neither.

`show/connectivity.yaml` records r2's ping to 10.1.0.5 as a success.
Batfish's traceroute for it is compared by `test_connectivity_matrix`.
A model in which r1 itself takes the traffic for an address it publishes,
whatever the entry's MAC address, has the trace enter r1 and be
discarded by `FROM-LAN` (DENIED_IN). The ping to 10.1.0.6 is not in the
matrix: no device answers for it, and Batfish models an unanswered
address in a connected subnet as delivered to the subnet, so its
disposition there would not tell r1 from the subnet. What r1 does with
it is in r2's ARP table and r1's `TO-UNUSED` counter.

## What Batfish reads

`show configuration | display set` prints each published entry as two
lines, one with `mac` and one with `publish` alone
(`configs/r1/show_configuration_|_display_set.txt`, lines 12 to 15):

    set interfaces ge-0/0/0 unit 0 family inet address 10.1.0.1/24 arp 10.1.0.5 mac 00:00:5e:00:53:05
    set interfaces ge-0/0/0 unit 0 family inet address 10.1.0.1/24 arp 10.1.0.5 publish

`validation/parse_warnings.yaml` expects Batfish to recognize the
`publish` lines (`test_recognized_lines`, expected to fail for
batfish/batfish#10896). A Batfish that does not reads
both entries as unpublished, and its trace for r2's ping to 10.1.0.5 then
ends in the subnet, as the device's does, for that reason alone. Once it
reads them, `test_connectivity_matrix` compares what it does with a
published entry whose MAC address is not r1's.

`checks.yaml` checks that both LAN ports are up, that r1's entries are
published, that r2's ping to 10.1.0.5 is answered and its ping to
10.1.0.6 is not, that r2 resolved each address to its entry's MAC
address, and that r1's filter counted no packet to either address. Its
`collect` list records r2's two pings and r1's filter counters.

## Build

Built with `lab_builder` (see `infra/README.md`).
