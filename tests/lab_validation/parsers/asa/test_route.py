import pytest

from lab_validation.parsers.asa.commands.route import parse_show_route
from lab_validation.parsers.common.exceptions import UnrecognizedLinesError
from lab_validation.parsers.ios.models.routes import IosIpRoute

# From asa_access_group_subinterface.
_OUTPUT = """Codes: L - local, C - connected, S - static, R - RIP, M - mobile, B - BGP
       D - EIGRP, EX - EIGRP external, O - OSPF, IA - OSPF inter area
       N1 - OSPF NSSA external type 1, N2 - OSPF NSSA external type 2
       E1 - OSPF external type 1, E2 - OSPF external type 2
       i - IS-IS, su - IS-IS summary, L1 - IS-IS level-1, L2 - IS-IS level-2
       ia - IS-IS inter area, * - candidate default, U - per-user static route
       o - ODR, P - periodic downloaded static route, + - replicated route
Gateway of last resort is 10.0.0.2 to network 0.0.0.0

S*    0.0.0.0 0.0.0.0 [1/0] via 10.0.0.2, management
C        10.0.1.0 255.255.255.248 is directly connected, test
L        10.0.1.1 255.255.255.255 is directly connected, test
S        10.255.1.0 255.255.255.0 [1/0] via 10.0.1.2, test
"""


def test_parse_show_route() -> None:
    routes = parse_show_route(_OUTPUT)
    assert [r.network for r in routes] == [
        "0.0.0.0/0",
        "10.0.1.0/29",
        "10.0.1.1/32",
        "10.255.1.0/24",
    ]
    assert routes[3] == IosIpRoute(
        network="10.255.1.0/24",
        protocol="static",
        next_hop_ip="10.0.1.2",
        next_hop_int="test",
        admin=1,
        metric=0,
    )


@pytest.mark.parametrize(
    "output",
    [
        "",
        "ERROR: % Invalid input detected at '^' marker.\\n",
        _OUTPUT + "something else\\n",
        _OUTPUT + "V        10.9.0.0 255.255.255.0 connected by VPN, test\\n",
        _OUTPUT.replace("S        10.255.1.0", "Z        10.255.1.0"),
    ],
)
def test_parse_show_route_unrecognized(output: str) -> None:
    with pytest.raises(UnrecognizedLinesError):
        parse_show_route(output)
