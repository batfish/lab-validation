from pathlib import Path

import pytest
from pybatfish.datamodel import NextHopDiscard, NextHopIp

from lab_validation.validators.batfish_models.routes import BgpRibRoute

from .CumulusFrrValidator import CumulusFrrValidator
from .vendor_validator import ValidationError

# Real output from a Cumulus VX 3 node, trimmed: a path the node originated and
# one learned over eBGP.
SHOW_IP_BGP_VRF_ALL_JSON = """\
{"default": {"vrfId": 0, "vrfName": "default", "routes": {
"172.16.1.1/32": [{"valid": true, "bestpath": true, "pathFrom": "external",
  "prefix": "172.16.1.1", "prefixLen": 32, "med": 0, "weight": 32768,
  "peerId": "(unspec)", "aspath": "", "origin": "IGP",
  "nexthops": [{"ip": "0.0.0.0", "afi": "ipv4", "used": true}]}],
"192.168.123.2/32": [{"valid": true, "bestpath": true, "pathFrom": "external",
  "prefix": "192.168.123.2", "prefixLen": 32, "med": 0, "weight": 0,
  "peerId": "10.12.11.2", "aspath": "65002", "origin": "IGP",
  "nexthops": [{"ip": "10.12.11.2", "afi": "ipv4", "used": true}]}]
}}}
"""


def _validator(tmp_path: Path, show_bgp: str) -> CumulusFrrValidator:
    (tmp_path / CumulusFrrValidator.SHOW_BGP_FILENAME_TXT).write_text(show_bgp)
    return CumulusFrrValidator(tmp_path)


def _batfish_routes(learned_as_path: str) -> list[BgpRibRoute]:
    return [
        BgpRibRoute(
            next_hop,
            vrf="default",
            network=network,
            protocol="bgp",
            as_path=as_path,
            metric=0,
            local_preference=100,
            communities=[],
            origin_protocol=None,
            origin_type="igp",
            weight=weight,
            tag=None,
        )
        for network, next_hop, as_path, weight in [
            ("172.16.1.1/32", NextHopDiscard(), "", 32768),
            ("192.168.123.2/32", NextHopIp("10.12.11.2"), learned_as_path, 0),
        ]
    ]


def test_validate_bgp_rib_routes_match(tmp_path: Path) -> None:
    validator = _validator(tmp_path, SHOW_IP_BGP_VRF_ALL_JSON)
    assert validator.validate_bgp_rib_routes(_batfish_routes("65002")) == {}


def test_validate_bgp_rib_routes_as_path_mismatch(tmp_path: Path) -> None:
    validator = _validator(tmp_path, SHOW_IP_BGP_VRF_ALL_JSON)
    failures = validator.validate_bgp_rib_routes(_batfish_routes("65003"))
    assert len(failures) == 1
    assert "as_path" in next(iter(failures.values()))


@pytest.mark.parametrize("show_bgp", ["", "bgpd is not running\n"])
def test_validate_bgp_rib_routes_no_bgp(tmp_path: Path, show_bgp: str) -> None:
    validator = _validator(tmp_path, show_bgp)
    assert validator.validate_bgp_rib_routes([]) == {}
    failures = validator.validate_bgp_rib_routes(_batfish_routes("65002"))
    assert list(failures.values()) == ["No_match_found_on_the_left"] * 2


def test_validate_bgp_rib_routes_not_collected(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="was not collected"):
        CumulusFrrValidator(tmp_path).validate_bgp_rib_routes([])
