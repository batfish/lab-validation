"""Parser for ASA's "show bgp"."""

from ...common.exceptions import UnrecognizedLinesError


def parse_show_bgp(output: str) -> list[None]:
    """Parses ASA's "show bgp" of a device that does not run BGP.

    A BGP table raises: there is no captured output of one to write its parser
    against.
    """
    if output.strip() != "% BGP not active":
        raise UnrecognizedLinesError(f"Unsupported show bgp output:\n{output}")
    return []
