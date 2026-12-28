# iosxe_predefined_acl

One Cisco IOS-XE router (CSR1000v 17.3.8a) that refers to an access list
the software defines on its own, without defining it in its configuration.
It is the lab for batfish/batfish#8653: Batfish reports references to
system-defined access lists as undefined references, because those lists
never appear in the running configuration.

The issue links the Catalyst 4500 control plane policing guide, whose
system-defined access lists are `system-cpp-*`. The CSR1000v does not
have those, so this lab covers `meraki-fqdn-dns` only.

## What the device does

IOS-XE 17.3 on the CSR1000v defines one IPv4 access list on its own,
`meraki-fqdn-dns`. `show ip access-lists` lists it as an empty extended
access list (`Extended IP access list meraki-fqdn-dns`, with no entries),
and `show running-config` never shows its definition. The device accepts
references to it.

r1 refers to it twice:

- `ip access-group meraki-fqdn-dns in` on Loopback0;
- `match ip address meraki-fqdn-dns` in route-map `PREDEFINED_ACL`, which
  BGP applies to `network 192.0.2.0/24`.

Route-map `UNDEFINED_ACL` does the same with `NO_SUCH_ACL`, a name nothing
defines, as a control. It is applied to `network 198.51.100.0/24`.

On the device both route-maps match every route in entry 10: both prefixes
are in the BGP table with local preference 200 (`show/r1/show_ip_bgp_all.txt`).
In a route-map, the empty system-defined list matches every route, the
same way a list that does not exist does.

## What the lab tests

- `test_undefined_references`: every IPv4 access list that Batfish reports
  as an undefined reference must be missing from the device's
  `show ip access-lists` (`show/r1/show_ip_access-lists.txt`). A report of
  `meraki-fqdn-dns` fails the test. `NO_SUCH_ACL` is not on the device, so
  a report of it passes; the test does not require one.
- `test_bgp_rib_routes`: both prefixes with local preference 200.

r1 has no links and no BGP neighbors. `checks.yaml` checks that Loopback0 is
up and that both static routes BGP originates from are installed.
