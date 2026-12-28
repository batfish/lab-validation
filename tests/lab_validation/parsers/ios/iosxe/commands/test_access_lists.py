from lab_validation.parsers.ios.commands.access_lists import (
    parse_show_ip_access_lists,
)

# IOS-XE 17.3 (CSR1000v). meraki-fqdn-dns is defined by the software and has
# no line in the running configuration.
SHOW_IP_ACCESS_LISTS = """\
Standard IP access list 10
    10 permit 10.0.0.0, wildcard bits 0.255.255.255
Standard IP access list LOCAL_STD
    10 permit 192.0.2.0, wildcard bits 0.0.0.255
Extended IP access list LOCAL_EXT
    10 permit ip any any
Extended IP access list meraki-fqdn-dns
Extended IP access list preauth_ipv4_acl (per-user)
    10 permit udp any any eq domain
"""


def test_parse_show_ip_access_lists() -> None:
    assert parse_show_ip_access_lists(SHOW_IP_ACCESS_LISTS) == {
        "10",
        "LOCAL_STD",
        "LOCAL_EXT",
        "meraki-fqdn-dns",
        "preauth_ipv4_acl",
    }


def test_parse_show_ip_access_lists_empty() -> None:
    assert parse_show_ip_access_lists("") == set()
