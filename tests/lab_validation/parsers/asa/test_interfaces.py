import pytest

from lab_validation.parsers.asa.commands.interfaces import parse_show_interface
from lab_validation.parsers.asa.models.interfaces import AsaInterface
from lab_validation.parsers.common.exceptions import UnrecognizedLinesError

# From asa_access_group_subinterface, with some counters left out.
_OUTPUT = """Interface GigabitEthernet0/0 "", is up, line protocol is up
  Hardware is i82540EM rev03, BW 1000 Mbps, DLY 10 usec
\tAuto-Duplex(Full-duplex), Auto-Speed(1000 Mbps)
\tAvailable but not configured via nameif
\tMAC address aac1.ab1f.d635, MTU not set
\tIP address unassigned
\t53 packets input, 4352 bytes, 0 no buffer
\tinput queue (blocks free curr/low): hardware (511/461)
Interface GigabitEthernet0/0.224 "test", is up, line protocol is up
  Hardware is i82540EM rev03, BW 1000 Mbps, DLY 10 usec
\tVLAN identifier 224
\tMAC address aac1.ab1f.d635, MTU 1500
\tIP address 10.0.1.1, subnet mask 255.255.255.248
  Traffic Statistics for "test":
\t50 packets input, 3060 bytes
      1 minute input rate 0 pkts/sec,  1 bytes/sec
      5 minute drop rate, 0 pkts/sec
"""


def test_parse_show_interface() -> None:
    assert parse_show_interface(_OUTPUT) == [
        AsaInterface(
            hardware_name="GigabitEthernet0/0",
            nameif="",
            line_up=True,
            bandwidth=1_000_000_000,
            prefix=None,
        ),
        AsaInterface(
            hardware_name="GigabitEthernet0/0.224",
            nameif="test",
            line_up=True,
            bandwidth=1_000_000_000,
            prefix="10.0.1.1/29",
        ),
    ]
    assert [i.name for i in parse_show_interface(_OUTPUT)] == [
        "GigabitEthernet0/0",
        "test",
    ]


def test_parse_show_interface_down() -> None:
    output = _OUTPUT.replace(
        '"test", is up, line protocol is up',
        '"test", is administratively down, line protocol is down',
    )
    assert [i.line_up for i in parse_show_interface(output)] == [True, False]


@pytest.mark.parametrize(
    "output",
    [
        "",
        "ERROR: % Invalid input detected at '^' marker.\\n",
        _OUTPUT + "ERROR: something\\n",
        _OUTPUT.replace("line protocol is up", "line protocol is unknown"),
        _OUTPUT.replace("BW 1000 Mbps", "BW 1000000 Kbit"),
        _OUTPUT.replace("IP address unassigned", "IP address unknown"),
    ],
)
def test_parse_show_interface_unrecognized(output: str) -> None:
    with pytest.raises(UnrecognizedLinesError):
        parse_show_interface(output)
