"""Undefined structure reference data model (Batfish undefinedReferences)."""

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class UndefinedReference:
    """One row of Batfish's undefinedReferences: a name a node's config refers
    to as a structure of ``struct_type`` that Batfish found no definition of.
    """

    struct_type: str
    ref_name: str
    context: str
