# eos_interface_default_enabled

What Arista cEOS 4.36.0.1F does with interfaces whose configuration has no
`shutdown` or `no shutdown` line: it leaves them enabled. The lab is for
batfish/batfish#5462, which reports Batfish marking such interfaces inactive.
Batfish matches the devices on every interface that
`test_interface_properties` compares. It deactivates management interfaces on
purpose, and the Arista validator does not compare them.

The issue's example is a management interface:

```
interface Management1
   mtu 1360
   vrf forwarding TESUTO
   ip address dhcp
   dhcp client accept default-route
```

The issue also says the same happens on production Ethernet interfaces,
with and without a LAG.

r1 and r2 are joined by four links. None of their interfaces has a
`shutdown` line. Each switch has:

- Ethernet1: a routed port.
- Ethernet2 and Ethernet3: LACP members (`channel-group 1 mode active`) of
  Port-Channel1, a routed port-channel.
- Ethernet4: an access port in VLAN 10, with SVI Vlan10.

The switches run one eBGP session over Ethernet1, one over Port-Channel1
and one over Vlan10, and each advertises its Loopback0.

On r1, Management0 is set up as the issue's Management1 is: `mtu 1360`,
in VRF TESUTO, with `no ip routing vrf TESUTO`. Its address is fixed
(`mgmt-ipv4` in the topology), without the two DHCP lines, because the
containerlab management network has no DHCP server. `management ssh` is
enabled in VRF TESUTO so that the switch can still be reached. r2's
Management0 is left as containerlab sets it up.

What the devices show:

- In `show interfaces | json` every interface is `interfaceStatus:
connected` and `lineProtocolStatus: up`. That includes r1's Management0
  in VRF TESUTO. EOS leaves an interface with no `shutdown` line
  administratively enabled.
- The running config on both switches has no `shutdown` line under any
  interface.
- r1 reports Management0 with `mtu: 1500` and `l3MtuConfigured: false`,
  although its running config has `mtu 1360`.

Batfish deactivates r1's Management0 with `Inactive_Reason` "Ignored
management interface" and keeps `Admin_Up` true.

`checks.yaml` checks that every interface of r1 that the lab is about, and
the matching interfaces on r2, are connected/up, and that the six eBGP
session ends are established. It also checks that each switch has the
other's loopback.

## Build

Built with `lab_builder` (see `infra/README.md`).
