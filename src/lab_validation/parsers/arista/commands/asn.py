def parse_asn(asn: str) -> int:
    """Read an AS number in asplain, or in asdot as <high>.<low>."""
    high, dot, low = asn.partition(".")
    if not dot:
        return int(asn)
    return int(high) * 65536 + int(low)
