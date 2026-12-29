# iosxe_zone_pair_inspect_return

Return traffic of a session inspected by an IOS-XE zone-based firewall.

Three Cisco CSR1000v routers (containerlab `cisco_csr1000v`, IOS-XE
17.03.08a) in a line. `fw` runs a zone-based firewall and no routing
protocol; `r1` and `r2` peer eBGP multihop on their link addresses
through it, with static routes to each other's link.

```text
         10.0.1.0/24                     10.0.2.0/24
  r1 Gi2 ----------- Gi2 fw Gi3 ----------- Gi2 r2
  AS 65001          INSIDE  OUTSIDE              AS 65002
  Loopback1 192.168.1.1/24              Loopback1 192.168.2.1/24
```

`fw` puts GigabitEthernet2 in zone `INSIDE` and GigabitEthernet3 in zone
`OUTSIDE`. Its only zone-pair is `INSIDE -> OUTSIDE`, with a
`policy-map type inspect` that inspects TCP and drops everything else.
There is no zone-pair `OUTSIDE -> INSIDE`.

## What the device does

Traffic that enters `OUTSIDE` and would leave `INSIDE` is dropped unless
it belongs to a session that `fw` inspected on its way from `INSIDE` to
`OUTSIDE`. On IOS-XE 17.03.08a:

- TCP connections that `r2` opens to `r1` (ports 22, 23 and 179, sourced
  from `r2`'s GigabitEthernet2) time out. `fw` drops their SYNs; with
  `log dropped-packets` under `parameter-map type inspect global` it logs
  each as `%FW-6-DROP_PKT: Dropping tcp pkt from GigabitEthernet3
10.0.2.2:<port> => 10.0.1.1:<port> ... due to No Zone-pair found`, and
  the `No Zone-pair found` counter of `show platform hardware qfp active
feature firewall drop all` rises by four per attempt. With the
  `zone-member` lines taken off `fw`, the same connections open, so it is
  `fw`, not `r1`, that refuses them.
- Connections that `r1` opens to `r2` on the same ports open. `fw`
  inspects them and lets `r2`'s replies (SYN-ACK and the rest of the
  session) back in to `r1`; `show policy-map type inspect zone-pair
sessions` lists the session, for BGP `(10.0.1.1:<port>)=>(10.0.2.2:179)
tcp SIS_OPEN`.
- It is inspection that lets the replies in. With the class action in
  `PM-IN-OUT` changed from `inspect` to `pass`, `fw` still forwards
  `r1`'s SYNs but keeps no session, and drops `r2`'s SYN-ACKs
  (`10.0.2.2:179 => 10.0.1.1:<port> ... tcp flag 0x12` `due to No
Zone-pair found`); the BGP session then never establishes.

None of `fw`'s firewall state is in the collected output: the lab's
collection gathers no zone-based firewall show command. What the
collected output shows is the result: the BGP session comes up, always
on the connection `r1` opens. `r1` and `r2` show the neighbor
Established in `show ip bgp all neighbor`, `r1` on an ephemeral local
port and `r2` on local port 179, and each has the other's Loopback1
subnet (`192.168.1.0/24` on `r2`, `192.168.2.0/24` on `r1`) as a BGP
route in `show ip route`.

A model of the zone-based firewall that filters only traffic leaving an
interface, and does not let in the return traffic of an inspected
session, finds no path for `r2`'s SYN-ACK to `r1`, so it does not
establish the session and predicts neither BGP route. That is
batfish/batfish#1296.

## Startup configs

`configs/<node>.cfg` are IOS CLI. vrnetlab prepends a bootstrap config
that creates the `admin` user and puts GigabitEthernet1 in the
`clab-mgmt` VRF; GigabitEthernet1 is in no security zone.

`checks.yaml` requires both links of `fw` up, the static routes, the BGP
session Established on both routers, and each router's BGP route to the
other's subnet.
