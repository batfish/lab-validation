# fortios_firewall_vip: a firewall policy whose dstaddr is a virtual IP

One FortiGate VM (containerlab `fortinet_fortigate`, FortiOS 8.0.3)
between two FRR hosts. A port-forwarding virtual IP (`config firewall
vip`) publishes h3's TCP port 80 as 10.1.1.99:8080 on the port2 side, and
the one firewall policy, 8, names that virtual IP in its `dstaddr`. This
is the construct of batfish/batfish#10679, after Fortinet's example of a
port-forwarding virtual IP, with shorter addresses.

```text
  h2 eth1 10.1.1.2 --- port2 10.1.1.1  fgt  10.2.2.1 port3 --- eth1 10.2.2.2 h3
                       VIP Internal_WebServer: 10.1.1.99:8080/tcp -> 10.2.2.2:80
```

| object                                  | setting                                                                        |
| --------------------------------------- | ------------------------------------------------------------------------------ |
| vip `Internal_WebServer`                | extip 10.1.1.99, extintf any, portforward, tcp, extport 8080, mappedport 80    |
| policy 8 `Example_Virtual_IP_in_Policy` | port2 to port3, srcaddr all, dstaddr `Internal_WebServer`, service ALL, accept |

No other policy exists, so traffic that policy 8 does not match meets the
implicit deny (policy 0).

## What the device does

The FortiGate's own policy lookup (`diagnose firewall iprope lookup`, the
CLI form of the GUI's policy lookup), which `checks.yaml` runs for each
packet below, reports:

| packet (in on port2)                 | device policy     | verdict |
| ------------------------------------ | ----------------- | ------- |
| tcp 10.1.1.2:40000 -> 10.1.1.99:8080 | 8                 | permit  |
| tcp 10.1.1.2:40000 -> 10.1.1.99:8081 | 0 (implicit deny) | deny    |
| tcp 10.1.1.2:40000 -> 10.2.2.2:80    | 0 (implicit deny) | deny    |

So a packet to the virtual IP's external address and port matches the
policy that names the virtual IP; the same packet on another port does not,
and neither does a packet sent straight to the mapped address. With policy
8 disabled the first lookup returned policy 0; with `set portforward
disable` on the virtual IP, tcp/8081 to 10.1.1.99 matched policy 8 too.
Flapping port2 and port3, disabling and re-enabling policy 8 and
redeploying the lab gave the same answers.

A TCP SYN from h2 to 10.1.1.99:8080 under `diagnose debug flow` shows the
translation (this output is not collected):

```text
received a packet(proto=6, 10.1.1.2:37249->10.1.1.99:8080) ... from port2. flag [S]
find DNAT: IP-10.2.2.2, port-80
VIP-10.2.2.2:80, outdev-unknown
DNAT 10.1.1.99:8080->10.2.2.2:80
find a route: flag=00000000 gw-0.0.0.0 via port3
```

The FortiGate also answers h2's ARP request for 10.1.1.99.

`validation/filter_matches.json` records the verdicts above for Batfish's
filter `zone~port2~to~zone~port3`, the one that holds the port2 to port3
policies, with each packet as it arrives on port2 (before translation).
The lab test `test_filter_matches` asks Batfish's `testFilters` for the
same packets.

## What Batfish does

Before batfish/batfish#10679 is fixed, Batfish reports every line of
`config firewall vip` as "This syntax is unrecognized", reports
`Internal_WebServer` in policy 8 as an undefined address, and drops policy
8 ("Policy edit block ignored: dstaddr must be set"). It then denies tcp to
10.1.1.99:8080 by the implicit deny.

## Notes

- The VM's evaluation license is reported invalid, and it does not forward
  traffic between the hosts; the debug flow stops after the route lookup.
  The lab therefore takes the device's verdicts from its policy lookup, as
  `fortios_policy_schedule` does, and sends no traffic. h3 runs no server.
- FortiOS 8.0.3 does not print `set protocol tcp` in the collected
  configuration: tcp is the default.
- The lookup command must fit the FortiOS terminal's 80 columns, or its
  echo wraps and the check times out waiting for it; the lab's addresses
  are short for that reason.
- No routing protocol runs. The hosts exist so that port2 and port3 are up.
