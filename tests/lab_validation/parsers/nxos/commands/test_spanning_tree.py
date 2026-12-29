from lab_validation.parsers.nxos.commands.spanning_tree import (
    parse_show_spanning_tree,
)

# `show spanning-tree` of NX-OS 10.3(9) (N9Kv) with one port of each port
# type: edge (Eth1/1), edge trunk (Eth1/2), network (Eth1/3), normal (Eth1/4).
_SHOW_STP = """
VLAN0001
  Spanning tree enabled protocol rstp
  Root ID    Priority    32769
             Address     0ccf.2a00.1b08
             This bridge is the root
             Hello Time  2  sec  Max Age 20 sec  Forward Delay 15 sec

  Bridge ID  Priority    32769  (priority 32768 sys-id-ext 1)
             Address     0ccf.2a00.1b08
             Hello Time  2  sec  Max Age 20 sec  Forward Delay 15 sec

Interface        Role Sts Cost      Prio.Nbr Type
---------------- ---- --- --------- -------- --------------------------------
Eth1/1           Desg FWD 4         224.1    Edge P2p
Eth1/2           Desg FWD 4         128.2    Edge P2p
Eth1/3           Desg BKN*4         128.3    Network P2p *BA_Inc
Eth1/4           Desg FWD 4         128.4    P2p

"""


def test_parse_show_spanning_tree() -> None:
    assert parse_show_spanning_tree(_SHOW_STP) == {
        "Ethernet1/1": True,
        "Ethernet1/2": True,
        "Ethernet1/3": False,
        "Ethernet1/4": False,
    }


def test_parse_show_spanning_tree_edge_in_any_vlan() -> None:
    text = _SHOW_STP + _SHOW_STP.replace("VLAN0001", "VLAN0010").replace(
        "128.4    P2p", "128.4    Edge P2p"
    )
    assert parse_show_spanning_tree(text)["Ethernet1/4"] is True


def test_parse_show_spanning_tree_no_stp() -> None:
    assert parse_show_spanning_tree("No spanning tree instance exists.\n") == {}
