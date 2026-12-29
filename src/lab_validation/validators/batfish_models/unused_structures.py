"""Unused structure data model (Batfish unusedStructures)."""

import attr


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class UnusedStructure:
    """One row of Batfish's unusedStructures: a structure of ``struct_type``
    a node's config defines that Batfish found no reference to."""

    struct_type: str
    struct_name: str
