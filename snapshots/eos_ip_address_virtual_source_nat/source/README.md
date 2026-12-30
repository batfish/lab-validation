# eos_ip_address_virtual_source_nat

How Arista EOS reads `ip address virtual source-nat [vrf <vrf>] address <ip>`
and `ipv6 address virtual source-nat [vrf <vrf>] address <ip6>`, and whether
anything the validator compares depends on them. Arista AVD renders the IPv4
form on EVPN leafs for each tenant VRF that has a diagnostic loopback.

Two cEOS nodes. Built with cEOS-lab 4.37.1F, not the 4.36.0.1F of the other
EOS labs; the collected data is from x86_64. r1 is the router under test; p1
has the same VRFs.

| Link             | VRF     | Subnet      | Session                                       |
| ---------------- | ------- | ----------- | --------------------------------------------- |
| r1 Et1 -- p1 Et1 | default | 10.0.1.0/31 | eBGP 65000-65001, `network` of each Loopback0 |
| r1 Et2 -- p1 Et2 | BLUE    | 10.1.1.0/31 | eBGP, `redistribute connected`                |
| r1 Et3 -- p1 Et3 | RED     | 10.2.1.0/31 | eBGP, `redistribute connected`                |

The default VRF uses `network` rather than `redistribute connected`, which would
also advertise Management0's subnet; Batfish does not include it.

r1's source-nat lines, one per case:

```
ip address virtual source-nat vrf default address 10.255.0.1   ! on Loopback0
ip address virtual source-nat vrf BLUE address 10.255.1.1      ! on Loopback1 (BLUE)
ip address virtual source-nat vrf RED address 10.255.2.1       ! on no interface
ip address virtual source-nat vrf UNDEF address 10.255.9.1     ! VRF not defined
ipv6 address virtual source-nat vrf BLUE address 2001:db8:ff:1::1
ipv6 address virtual source-nat address 2001:db8:ff::1         ! no `vrf`: default
```

What the device does (cEOS 4.37.1F):

- It accepts all six lines. `vrf UNDEF` is accepted even though UNDEF is not
  defined. `show running-config` prints `vrf default` as no `vrf`, puts the
  named-VRF lines first, and prints the whole group right after the last
  interface block.
- Nothing the validator compares changes. The lines add no address to
  `show interfaces`, `show ip route vrf all` or BGP: RED's 10.255.2.1 and
  UNDEF's 10.255.9.1, which are on no interface, appear in none of them.
  `show vrf` lists default, BLUE and RED, not UNDEF.

By hand on arm64, after collection (not in the collected data), with tcpdump
on p1:

- A ping from r1 out of a routed port that has its own address uses that
  address as the source, in every VRF and whatever source-nat says.
- With r1 Et2 changed to an access port in VLAN 10, `interface Vlan10` in
  BLUE with only `ip address virtual 10.10.10.1/24`, and
  `ip virtual-router mac-address` set, `ping vrf BLUE 10.10.10.2` left r1
  from 10.255.1.1. Changing BLUE's source-nat to 10.255.1.99, an address on
  no interface, made the pings leave from 10.255.1.99. They still got
  replies, though EOS installed no route or kernel address for 10.255.1.99.
  Without the line, the ping left from Loopback1's 10.255.1.1.

So the line sets the source address of traffic the switch originates out of
an interface that has only a virtual address. Batfish does not model the
source address of device-originated traffic, so only parsing is checked here.

The lab's tests:

- `test_recognized_lines` asserts, from `validation/parse_warnings.yaml`,
  that Batfish recognizes each source-nat line.
- The interface, main RIB and BGP RIB tests show that nothing else changes.

`checks.yaml` verifies the default-VRF session is up and that each VRF has
routes from the other node.
