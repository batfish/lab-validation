import pytest

from lab_validation.parsers.asa.commands.bgp import parse_show_bgp
from lab_validation.parsers.common.exceptions import UnrecognizedLinesError


def test_parse_show_bgp_not_active() -> None:
    assert parse_show_bgp("% BGP not active") == []


@pytest.mark.parametrize(
    "output", ["", "BGP table version is 2, local router ID is 10.0.0.1\n"]
)
def test_parse_show_bgp_unsupported(output: str) -> None:
    with pytest.raises(UnrecognizedLinesError):
        parse_show_bgp(output)
