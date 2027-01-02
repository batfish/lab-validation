"""Vendor profiles and constants for lab builder."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DynamicCommandGroup:
    """A two-phase, device-driven command expansion for the collector.

    Some operational state lives under a per-instance subtree whose instance
    names are not known until the device is queried (e.g. SR OS service VPRNs:
    each VPRN's route-table/interface state is at ``/state service vprn
    "<name>" ...``, and the set of ``<name>`` depends on the running config).
    Hardcoding the names means a lab whose VPRN is not literally the expected
    name is silently never collected.

    A DynamicCommandGroup runs ``discovery_command`` once, reads the list of
    instance names out of its JSON, then expands each of ``command_templates``
    (a ``{name}`` placeholder per discovered name) into a concrete command the
    collector runs like any other. This mirrors the dynamic per-VRF handling
    other vendors get for free from their ``... vrf all`` commands; SR OS has
    no ``vrf all`` form for these state paths, so the collector discovers the
    names itself.
    """

    # Command whose output enumerates the instances (run once).
    discovery_command: str
    # Per-instance command templates; "{name}" is replaced with each name.
    command_templates: list[str]
    # Top-level JSON key holding the list of instance objects.
    discovery_json_key: str = ""
    # Field in each instance object that holds the instance name.
    name_field: str = ""
    # For text output: a multiline regex whose first group is an instance
    # name. When set, the discovery output is not parsed as JSON.
    discovery_regex: str = ""


@dataclass(frozen=True)
class VendorProfile:
    """Configuration for a specific network OS in containerlab."""

    name: str
    containerlab_kind: str
    default_username: str
    default_password: str
    netmiko_device_type: str
    # Containerlab ethN to device interface name.
    # eth0 is always management; data interfaces start at eth1.
    interface_prefix: str
    interface_offset: int  # eth1 maps to <prefix>0/0/<offset>
    # Device port-number step per containerlab ethN (SONiC numbers
    # front-panel ports by lane: Ethernet0, Ethernet4, ...).
    interface_stride: int = 1
    # Run once per collection session before show_commands; output discarded.
    session_commands: list[str] = field(default_factory=list)
    show_commands: list[str] = field(default_factory=list)
    # Device-driven command expansion run after show_commands (see
    # DynamicCommandGroup). Empty for vendors whose per-instance state is
    # reachable with a single wildcard/"vrf all" command.
    dynamic_command_groups: list[DynamicCommandGroup] = field(default_factory=list)
    # FortiOS in multi-VDOM mode only: commands that work only under
    # "config global", and commands run in each VDOM. In that mode the
    # collector runs these instead of their show_commands entries.
    global_commands: list[str] = field(default_factory=list)
    vdom_commands: list[str] = field(default_factory=list)
    config_command: str = ""
    # Vendors whose Batfish input is several files per device (SONiC) map each
    # collecting command to its snapshot filename under
    # <config_dir>/<hostname>/. When set, config_command is unused.
    config_files: dict[str, str] = field(default_factory=dict)
    config_dir: str = "configs"
    boot_timeout_seconds: int = 600
    # Authenticate with the host's SSH keys instead of a password.
    ssh_use_keys: bool = False
    # vrnetlab serves the VM's serial console, which `device.console` logs
    # in on, as telnet on the container's address.
    serial_console: bool = False


# Startup configs for vrnetlab Juniper nodes must be in curly-brace format,
# not set format. They get concatenated with the vrnetlab init.conf and loaded
# as a config disk. The collected "show configuration | display set" output
# is what goes into the lab-validation snapshot.

# Commands every Junos profile runs.
_JUNOS_SHOW_COMMANDS = [
    "show configuration | display set",
    "show route instance | display json",
    "show interfaces | display json",
    "show route | display json",
    "show route protocol bgp detail | display json",
    # The AS path and origin of the EVPN routes the device originates, which
    # "show route" does not print.
    "show route table bgp.evpn.0 extensive | display json",
    "show version | display json",
    "show bgp neighbor | display json",
    "show ospf neighbor | display json",
    "show isis adjacency | display json",
    "show isis interface detail | display json",
    "show spanning-tree interface detail | display json",
    "show bfd session extensive | display json",
    # Static and learned ARP entries, with their flags (permanent, published).
    "show arp no-resolve | display json",
    # The firewall filters each logical interface applies, per family
    # and direction: what the JunosValidator checks Batfish's unused
    # firewall filters against.
    "show interfaces filters | display json",
]

VJUNOS_ROUTER = VendorProfile(
    name="junos",
    containerlab_kind="juniper_vjunosrouter",
    default_username="admin",
    default_password="admin@123",
    netmiko_device_type="juniper_junos",
    interface_prefix="ge-0/0/",
    interface_offset=0,  # eth1 -> ge-0/0/0, eth2 -> ge-0/0/1, ...
    show_commands=[
        *_JUNOS_SHOW_COMMANDS,
        # The ports of each bridge domain.
        "show bridge domain | display json",
    ],
    config_command="show configuration | display set",
    boot_timeout_seconds=900,
    serial_console=True,
)

VJUNOS_SWITCH = VendorProfile(
    name="junos",
    containerlab_kind="juniper_vjunosswitch",
    default_username="admin",
    default_password="admin@123",
    netmiko_device_type="juniper_junos",
    interface_prefix="ge-0/0/",
    interface_offset=0,
    show_commands=[
        *_JUNOS_SHOW_COMMANDS,
        # The ports of each VLAN.
        "show vlans | display json",
    ],
    config_command=VJUNOS_ROUTER.config_command,
    boot_timeout_seconds=900,
    serial_console=True,
)

VJUNOS_EVOLVED = VendorProfile(
    name="junos",
    containerlab_kind="juniper_vjunosevolved",
    default_username="admin",
    default_password="admin@123",
    netmiko_device_type="juniper_junos",
    interface_prefix="et-0/0/",
    interface_offset=0,
    show_commands=_JUNOS_SHOW_COMMANDS,
    config_command=VJUNOS_ROUTER.config_command,
    boot_timeout_seconds=1200,
    serial_console=True,
)

VSRX = VendorProfile(
    name="junos",
    containerlab_kind="juniper_vsrx",
    default_username="admin",
    default_password="admin@123",
    netmiko_device_type="juniper_junos",
    interface_prefix="ge-0/0/",
    interface_offset=0,
    show_commands=_JUNOS_SHOW_COMMANDS,
    config_command=VJUNOS_ROUTER.config_command,
    boot_timeout_seconds=900,
    serial_console=True,
)

CRPD = VendorProfile(
    name="junos",
    containerlab_kind="juniper_crpd",
    default_username="root",
    default_password="clab123",
    netmiko_device_type="juniper_junos",
    interface_prefix="eth",
    interface_offset=1,  # cRPD uses linux interface names directly
    show_commands=_JUNOS_SHOW_COMMANDS,
    config_command=VJUNOS_ROUTER.config_command,
    boot_timeout_seconds=60,
)

ARISTA_CEOS = VendorProfile(
    name="arista",
    containerlab_kind="arista_ceos",
    default_username="admin",
    default_password="admin",
    netmiko_device_type="arista_eos",
    interface_prefix="Ethernet",
    interface_offset=1,  # eth1 -> Ethernet1, eth2 -> Ethernet2, ...
    show_commands=[
        "show running-config",
        "show interfaces | json",
        "show interfaces switchport | json",
        "show ip route vrf all | json",
        "show ip bgp vrf all | json",
        # Each BGP path's communities, which the command above does not print.
        "show bgp ipv4 unicast detail vrf all | json",
        "show ip bgp neighbors vrf all | json",
        "show bgp evpn | json",
        # Each EVPN path's route targets and standard communities, which the
        # command above does not print.
        "show bgp evpn detail | json",
        # Each L2 VNI's VLAN, and the remote VTEPs each VLAN floods BUM
        # traffic to (AristaValidator.validate_vxlan_vni_properties). Both
        # print an empty map on a node with no Vxlan interface.
        "show vxlan vni | json",
        "show vxlan flood vtep | json",
        "show version | json",
        "show ip ospf neighbor | json",
        "show isis neighbors | json",
        "show vrf | json",
        "show tacacs | json",
    ],
    config_command="show running-config",
    boot_timeout_seconds=300,
)

# Nokia SR-SIM is a native container (loaded via `docker load`), not a
# VM-in-container. A simple 2-node lab uses the integrated model with the
# default SR-1 chassis (single container per node). Datapath ports are named
# L/M/c/P on SR OS; containerlab link endpoints encode this as eL-M-cC-P
# (see _eth_to_vendor_interface), so this profile does not use the
# prefix+offset interface model. SR-SIM will not boot without a license
# mounted at /nokia/license/license.txt (provided via the clab `license:` key).
NOKIA_SRSIM = VendorProfile(
    name="sros",
    containerlab_kind="nokia_srsim",
    default_username="admin",
    default_password="admin",
    netmiko_device_type="nokia_sros",
    interface_prefix="",  # unused; SR OS ports are mapped from eL-M-cC-P
    interface_offset=0,
    # SR OS exposes operational data in a separate "state" tree, navigable like config
    # (MD-CLI User Guide §3.3). The `info` command renders it; the `json` MODIFIER emits
    # indented JSON IETF format keyed by the nokia-state YANG modules -- the SR OS analog
    # of Junos `show | display json`. The validator deserializes that JSON against the
    # state YANG (no pyparsing of show tables). We ALSO keep a few plain-text `show ...`
    # outputs for human cross-reading.
    #
    # JSON word order matters: modifiers come BEFORE the path -- `info json /state ...`
    # (cf. guide `info detail /state system`). Our earlier "SR-SIM has no JSON" finding
    # was a syntax bug: we put `json` AFTER the path (`info /state ... json`), which SR OS
    # parsed as a bogus element name and rejected with "MGMT_CORE #2201: Unknown element
    # 'json'". CONFIRMED LIVE on SR-SIM 26.3.R1 (2026-06-05 re-collect): all 7 state paths
    # return valid JSON keyed by the nokia-state YANG. Only `show` cannot pipe to json on
    # SR OS; JSON is an `info`-family feature. (26.3.R1 MD-CLI Quick Reference, Table 4.)
    #
    # List nodes (interface, neighbor) require a `*` wildcard to dump all entries;
    # container nodes (system, route-table, bgp rib) take no key. ospf/isis return empty
    # when not configured.
    show_commands=[
        "admin show configuration",  # config: MD-CLI brace form (parsed by Batfish)
        # Structured state as JSON (nokia-state YANG) -- machine-parsed by the validator:
        "info json /state system",
        'info json /state router "Base" interface *',
        'info json /state router "Base" route-table',
        'info json /state router "Base" bgp neighbor *',
        'info json /state router "Base" bgp rib',
        'info json /state router "Base" ospf *',
        'info json /state router "Base" isis *',
        # VPRN (multi-VRF) state is collected dynamically -- see
        # dynamic_command_groups below -- because the VPRN names are not known
        # until the device is queried.
        # Plain-text (human-readable, cross-check):
        "show version",
        "show router interface",
        "show router route-table",
        "show router bgp summary",
        "show router bgp routes",
        "show router ospf neighbor",
        "show router isis adjacency",
    ],
    # VPRN (multi-VRF) state. A non-Base router instance is a `service vprn`
    # whose state lives under `/state service vprn "<name>" ...` (same
    # nokia-state schema as the Base route-table/interface trees). Unlike the
    # `vrf all` form other vendors expose, SR OS has no single command that
    # dumps every VPRN's route-table unwrapped, so the collector first
    # enumerates the VPRN names (the `oper-service-id` wildcard returns just
    # name + id per VPRN -- a small payload) and then collects each VPRN's
    # route-table, interface, and BGP neighbor state under the per-VPRN
    # filenames the SrosValidator discovers by glob. A device with no VPRN yields no
    # names and therefore no files (vs. the old hardcoded `"red"` probe that
    # wrote an empty `{}` on every node). CONFIRMED LIVE on SR-SIM 26.3.R1
    # (2026-06-11): the discovery wildcard returns
    # {"nokia-state:vprn": [{"service-name": "RED", "oper-service-id": 100}, ...]}
    # and the per-VPRN paths return the unwrapped nokia-state:unicast /
    # nokia-state:interface shapes the parsers expect.
    dynamic_command_groups=[
        DynamicCommandGroup(
            discovery_command="info json /state service vprn * oper-service-id",
            discovery_json_key="nokia-state:vprn",
            name_field="service-name",
            command_templates=[
                'info json /state service vprn "{name}" route-table',
                'info json /state service vprn "{name}" interface *',
                'info json /state service vprn "{name}" bgp neighbor *',
            ],
        ),
    ],
    config_command="admin show configuration",
    boot_timeout_seconds=600,
)

CISCO_N9KV = VendorProfile(
    name="nx",
    containerlab_kind="cisco_n9kv",
    default_username="admin",
    default_password="admin",
    netmiko_device_type="cisco_nxos",
    interface_prefix="Ethernet1/",
    interface_offset=1,  # eth1 -> Ethernet1/1, eth2 -> Ethernet1/2, ...
    show_commands=[
        "show running-config",
        "show interface",
        "show ip route vrf all",
        "show ip bgp vrf all",
        "show ip bgp all neighbor",
        "show isis adjacency",
        "show version",
        "show vrf",
        # EVPN routes (NxosValidator.validate_evpn_rib_routes) and the
        # per-VNI ingress replication list, i.e. the VTEPs each L2 VNI floods
        # BUM traffic to (NxosValidator.validate_vxlan_vni_properties).
        "show bgp l2vpn evpn",
        "show nve vni ingress-replication",
        # Every VNI of the NVE with its state, type (L2 with its VLAN, L3
        # with its VRF) and multicast group (NxosValidator's
        # validate_vxlan_vni_properties and validate_vxlan_l3_vnis).
        "show nve vni",
        # Edge ports of spanning tree (NxosValidator's
        # validate_interface_properties, against Spanning_Tree_Portfast), and
        # each port's configured type, BPDU filter and guard and loop and
        # root guard, which Batfish does not model.
        "show spanning-tree",
        "show spanning-tree detail",
        # EIGRP neighbors (NxosValidator.validate_igp_adjacencies) and
        # topology, in every VRF.
        "show ip eigrp neighbors detail vrf all",
        "show ip eigrp topology vrf all",
    ],
    config_command="show running-config",
    boot_timeout_seconds=900,
)

# Cisco CSR1000v (IOS-XE) under vrnetlab. GigabitEthernet1 is the
# management interface, in the clab-mgmt VRF that vrnetlab's bootstrap
# config creates; data links start at GigabitEthernet2. Filenames match the
# existing IOS-XE snapshots that IosValidator reads.
CISCO_CSR1000V = VendorProfile(
    name="iosxe",
    containerlab_kind="cisco_csr1000v",
    default_username="admin",
    default_password="admin",
    netmiko_device_type="cisco_xe",
    interface_prefix="GigabitEthernet",
    interface_offset=2,  # eth1 -> GigabitEthernet2, eth2 -> GigabitEthernet3, ...
    show_commands=[
        "show running-config",
        "show version",
        "show interfaces",
        "show ip route",
        "show ip bgp all",
        "show ip bgp all detail",
        "show ip bgp all neighbor",
        "show ip ospf neighbor",
        "show clns neighbors",
        "show ip eigrp neighbors",
        "show ip eigrp topology",
        "show ip protocols",
        # Lists every IPv4 access list the device has, including those the
        # software defines without a line in the running configuration;
        # IosValidator checks Batfish's undefined references against it.
        "show ip access-lists",
        # Names the route-map "ip local policy route-map" applies to traffic
        # the router originates; IosValidator checks Batfish's unused
        # structures against it.
        "show ip local policy",
        # IosValidator compares each tunnel interface's session status with
        # Batfish's ipsecSessionStatus. It prints no keys.
        "show crypto session detail",
    ],
    # IosValidator reads show_ip_route_vrf_<name>.txt for each VRF listed in
    # show_vrf.txt. "show vrf" has no JSON form on IOS-XE 17.3. The header
    # and VRF rows are indented two spaces, interface continuation lines
    # further.
    dynamic_command_groups=[
        DynamicCommandGroup(
            discovery_command="show vrf",
            # "show ip eigrp neighbors" lists the default VRF only.
            command_templates=[
                "show ip route vrf {name}",
                "show ip eigrp vrf {name} neighbors",
            ],
            discovery_regex=r"^  (?!Name\s)(\S+)\s+\S",
        ),
    ],
    config_command="show running-config",
    boot_timeout_seconds=900,
)

# Cisco IOS XR under vrnetlab: cisco_xrv (IOS XRv) and cisco_xrv9k (IOS
# XRv 9000). Data links start at GigabitEthernet0/0/0/0. Filenames match the
# existing IOS-XR snapshots that IosXrValidator reads.
# IOS XR prints a timestamp line before each command's output; the
# IosXrValidator parsers expect output without it.
IOSXR_SESSION_COMMANDS = ["terminal exec prompt no-timestamp"]

IOSXR_SHOW_COMMANDS = [
    "show running-config",
    "show version",
    "show interfaces",
    "show route",
    "show route vrf all",
    "show bgp all all",
    "show bgp all all neighbors",
    "show bgp vrf all neighbors",
    "show ospf neighbor",
]

CISCO_XRV = VendorProfile(
    name="iosxr",
    containerlab_kind="cisco_xrv",
    default_username="clab",
    default_password="clab@123",
    netmiko_device_type="cisco_xr",
    interface_prefix="GigabitEthernet0/0/0/",
    interface_offset=0,  # eth1 -> GigabitEthernet0/0/0/0, ...
    session_commands=IOSXR_SESSION_COMMANDS,
    show_commands=IOSXR_SHOW_COMMANDS,
    config_command="show running-config",
    boot_timeout_seconds=900,
)

CISCO_XRV9K = VendorProfile(
    name="iosxr",
    containerlab_kind="cisco_xrv9k",
    default_username="clab",
    default_password="clab@123",
    netmiko_device_type="cisco_xr",
    interface_prefix="GigabitEthernet0/0/0/",
    interface_offset=0,
    session_commands=IOSXR_SESSION_COMMANDS,
    show_commands=IOSXR_SHOW_COMMANDS,
    config_command="show running-config",
    boot_timeout_seconds=1200,
)

# Cisco ASAv under vrnetlab. Management0/0 is the management interface;
# data links start at GigabitEthernet0/0. The bootstrap config sets the
# enable password to the login password.
CISCO_ASAV = VendorProfile(
    name="asa",
    containerlab_kind="cisco_asav",
    default_username="admin",
    default_password="CiscoAsa1!",
    netmiko_device_type="cisco_asa",
    interface_prefix="GigabitEthernet0/",
    interface_offset=0,  # eth1 -> GigabitEthernet0/0, ...
    show_commands=[
        "show running-config",
        "show version",
        "show interface",
        "show route",
        "show bgp",
        "show bgp neighbors",
        "show ospf neighbor",
        # ACLs as the ASA expands them (object-groups to single entries), with
        # hit counts, and the connection table: what the ASA permitted.
        "show access-list",
        "show conn",
        # The AAA servers the ASA has, per server group, with each group's
        # protocol: what test_tacacs_servers compares with Batfish's
        # TACACS_Servers.
        "show aaa-server",
    ],
    config_command="show running-config",
    boot_timeout_seconds=900,
)

# Fortinet FortiGate (FortiOS) under vrnetlab. port1 is the management
# interface; data links start at port2. Filenames match the existing FortiOS
# snapshots that FortiosValidator reads. netmiko's fortinet driver sets
# console output to standard, so output is not paged.
FORTIGATE = VendorProfile(
    name="fortios",
    containerlab_kind="fortinet_fortigate",
    default_username="admin",
    default_password="admin",
    netmiko_device_type="fortinet",
    interface_prefix="port",
    interface_offset=2,  # eth1 -> port2, eth2 -> port3, ...
    show_commands=[
        "show",
        "get system status",
        "get system interface",
        "get system interface physical",
        "get router info routing-table all",
        "get router info bgp network",
        "get router info bgp summary",
        "get router info bgp neighbors",
        "get router info ospf neighbor",
        # IPsec settings with their defaults, most of which show omits, and the
        # tunnels and how many of their selectors are up. (get vpn ipsec tunnel
        # details and diagnose vpn ike gateway list print the SA keys.)
        "show full-configuration vpn ipsec phase1-interface",
        "show full-configuration vpn ipsec phase2-interface",
        "get vpn ipsec tunnel summary",
    ],
    global_commands=[
        "get system interface",
        "get system interface physical",
    ],
    vdom_commands=[
        "get router info routing-table all",
        "get router info bgp network",
        "get router info bgp summary",
        "get router info bgp neighbors",
        "get router info ospf neighbor",
        "show full-configuration vpn ipsec phase1-interface",
        "show full-configuration vpn ipsec phase2-interface",
        "get vpn ipsec tunnel summary",
    ],
    config_command="show",
    boot_timeout_seconds=900,
)

AOSCX = VendorProfile(
    name="aoscx",
    containerlab_kind="aruba_aoscx",
    default_username="admin",
    default_password="admin",
    netmiko_device_type="aruba_aoscx",
    interface_prefix="1/1/",
    interface_offset=1,  # eth1 -> 1/1/1, eth2 -> 1/1/2, ...
    show_commands=[
        "show running-config",
        "show startup-config json",
        "show interface",
        "show ip interface",
        "show ip route",
        "show ip route all-vrfs",
        "show ip route static",
        "show ip route summary",
        "show ipv6 route all-vrfs",
        "show vrf",
        "show vlan",
        "show version",
        "show bgp summary",
        "show bgp ipv4 unicast",
        "show bgp ipv4 unicast neighbors",
        "show bgp l2vpn evpn",
        "show ip ospf neighbors",
        "show ip ospf interface",
    ],
    config_command="show running-config",
    boot_timeout_seconds=900,
)

# SONiC (sonic-vm) SSH lands in a bash shell. FRR runs in the bgp container;
# the host "vtysh" wrapper execs into it. Batfish reads the device as a
# sonic_configs/<hostname>/ folder holding config_db.json and frr.conf.
SONIC_VM = VendorProfile(
    name="sonic",
    containerlab_kind="sonic-vm",
    default_username="admin",
    default_password="admin",
    netmiko_device_type="linux",
    interface_prefix="Ethernet",
    interface_offset=0,  # eth1 -> Ethernet0, eth2 -> Ethernet4, ...
    interface_stride=4,
    show_commands=[
        "sonic-cfggen -d --print-data",
        "vtysh -c 'show running-config'",
        "show version",
        "show interfaces status",
        "show ip interfaces",
        "show ipv6 interfaces",
        "show vlan brief",
        "vtysh -c 'show interface vrf all'",
        "vtysh -c 'show vrf'",
        "vtysh -c 'show ip route vrf all json'",
        "vtysh -c 'show ipv6 route vrf all json'",
        "vtysh -c 'show bgp vrf all ipv4 unicast json'",
        "vtysh -c 'show bgp vrf all ipv6 unicast json'",
        "vtysh -c 'show bgp vrf all summary json'",
    ],
    config_files={
        "sonic-cfggen -d --print-data": "config_db.json",
        "vtysh -c 'show running-config'": "frr.conf",
    },
    config_dir="sonic_configs",
    boot_timeout_seconds=600,
)

# FRRouting (containerlab `frr` kind). The containerlab-<version> image runs
# an SSH server; root gets a shell and accepts only the host's public keys,
# which containerlab installs. Batfish reads FRR as a Cumulus concatenated
# file, which build_snapshot assembles from the running config.
FRR = VendorProfile(
    name="frr",
    containerlab_kind="frr",
    default_username="root",
    default_password="",
    netmiko_device_type="linux",
    interface_prefix="eth",
    interface_offset=1,  # FRR uses linux interface names directly
    ssh_use_keys=True,
    show_commands=[
        "vtysh -c 'show running-config'",
        "vtysh -c 'show version'",
        "vtysh -c 'show interface vrf all'",
        "vtysh -c 'show vrf'",
        "vtysh -c 'show ip route vrf all json'",
        "vtysh -c 'show ip ospf neighbor json'",
        "vtysh -c 'show ip ospf database'",
        "vtysh -c 'show bgp vrf all ipv4 unicast json'",
        # The only form that prints each path's communities.
        "vtysh -c 'show bgp vrf all ipv4 unicast detail json'",
        "vtysh -c 'show bgp vrf all summary json'",
        # EVPN type-5 and type-3 routes (FrrValidator.validate_evpn_rib_routes).
        "vtysh -c 'show bgp l2vpn evpn route type prefix'",
        "vtysh -c 'show bgp l2vpn evpn route type multicast'",
        "vtysh -c 'show evpn vni json'",
    ],
    config_command="vtysh -c 'show running-config'",
    boot_timeout_seconds=120,
)

VENDOR_PROFILES: dict[str, VendorProfile] = {
    "juniper_vjunosrouter": VJUNOS_ROUTER,
    "juniper_vjunosswitch": VJUNOS_SWITCH,
    "juniper_vjunosevolved": VJUNOS_EVOLVED,
    "juniper_vsrx": VSRX,
    "juniper_crpd": CRPD,
    "arista_ceos": ARISTA_CEOS,
    "cisco_n9kv": CISCO_N9KV,
    "cisco_csr1000v": CISCO_CSR1000V,
    "cisco_xrv": CISCO_XRV,
    "cisco_xrv9k": CISCO_XRV9K,
    "cisco_asav": CISCO_ASAV,
    "fortinet_fortigate": FORTIGATE,
    "nokia_srsim": NOKIA_SRSIM,
    "aruba_aoscx": AOSCX,
    "sonic-vm": SONIC_VM,
    "frr": FRR,
}


def get_profile(containerlab_kind: str) -> VendorProfile:
    """Get the vendor profile for a containerlab kind."""
    if containerlab_kind not in VENDOR_PROFILES:
        supported = ", ".join(VENDOR_PROFILES.keys())
        raise ValueError(
            f"Unsupported containerlab kind: {containerlab_kind}. "
            f"Supported: {supported}"
        )
    return VENDOR_PROFILES[containerlab_kind]


def command_to_filename(command: str) -> str:
    """Convert a show command to the filename convention used by lab-validation.

    Spaces and path slashes collapse to underscores (so SR OS state paths like
    "info /state router bgp neighbor" do not create spurious subdirectories). Shell-
    unfriendly characters from SR OS MD-CLI paths -- double quotes around list keys and
    the "*" list-wildcard -- are stripped. The "|" of piped commands is preserved (it is
    part of the established Junos/EOS filename convention).

    Examples:
        "show route | display json"                  -> "show_route_|_display_json.txt"
        'info json /state router "Base" interface *' -> "info_json_state_router_Base_interface.txt"
    """
    cleaned = command.replace('"', "").replace("*", "")
    return re.sub(r"[ /]+", "_", cleaned).strip("_") + ".txt"
