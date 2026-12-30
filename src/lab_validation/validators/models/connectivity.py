from collections.abc import Generator, Iterator, Sequence
from copy import deepcopy
from enum import Enum
from typing import Any, ClassVar

import attr
from cerberus import Validator
from pybatfish.datamodel import HeaderConstraints


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class Flow:
    """Represents a flow

    Protocol and ports are given by exactly one of `application` and `headers`,
    the latter holding HeaderConstraints fields.
    """

    SCHEMA: ClassVar = {
        "src_ip": {"type": "string"},
        "dst_ip": {"type": "string", "required": True},
        "application": {"type": "string"},
        "headers": {
            "type": "dict",
            "empty": False,
            # These are src_ip, dst_ip, and application.
            "keysrules": {"forbidden": ["srcIps", "dstIps", "applications"]},
        },
    }

    src_ip: str | None = attr.ib(default=None)
    dst_ip: str
    application: str | None = attr.ib(default=None)
    headers: dict[str, Any] | None = attr.ib(default=None)

    def __attrs_post_init__(self) -> None:
        if (self.application is None) == (self.headers is None):
            raise ValueError(
                f"Flow to {self.dst_ip} needs exactly one of application and headers"
            )
        # Rejects unknown header fields when the file is loaded.
        self.header_constraints()

    def header_constraints(self) -> HeaderConstraints:
        return HeaderConstraints(
            srcIps=self.src_ip,
            dstIps=self.dst_ip,
            applications=self.application,
            **(self.headers or {}),
        )

    def __str__(self) -> str:
        traffic = self.application or ", ".join(
            f"{k}={v}" for k, v in (self.headers or {}).items()
        )
        return f"{self.src_ip or 'any source'} -> {self.dst_ip} ({traffic})"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Flow":
        return Flow(**d)


class Disposition(Enum):
    """Expected flow disposition"""

    # coarse-grained flow disposition
    SUCCESS = "success"
    FAILURE = "failure"

    # fine-grained disposition - success
    ACCEPTED = "accepted"
    DELIVERED_TO_SUBNET = "delivered_to_subnet"
    EXITS_NETWORK = "exits_network"

    # fine-grained disposition - failure
    DENIED_IN = "denied_in"
    DENIED_OUT = "denied_out"
    NO_ROUTE = "no_route"
    NULL_ROUTED = "null_routed"
    NEIGHBOR_UNREACHABLE = "neighbor_unreachable"
    LOOP = "loop"
    INSUFFICIENT_INFO = "insufficient_info"

    @staticmethod
    def of(value: str) -> "Disposition":
        return Disposition[value.upper()]


class Direction(Enum):
    """Which packets the device's answer covers"""

    # Only the flow itself, as in Cisco ASA packet-tracer.
    FORWARD = "forward"
    # The flow and its replies, as in ping or a TCP connect.
    ROUND_TRIP = "round_trip"


@attr.s(frozen=True, auto_attribs=True, kw_only=True)
class Connectivity:
    """Contains connectivity information needed to validate Batfish traceroute for one flow."""

    SCHEMA: ClassVar = {
        "src_hostname": {"type": "string", "required": True},
        # if present, cannot be empty
        "src_location": {"type": "string", "empty": False},
        "disposition": {
            "type": "string",
            "allowed": [var.value for var in Disposition],
            "required": True,
        },
        "direction": {"type": "string", "allowed": [var.value for var in Direction]},
        "flow": {"type": "dict", "schema": Flow.SCHEMA, "required": True},
    }

    src_hostname: str
    src_location: str | None = attr.ib(default=None)
    disposition: Disposition
    flow: Flow
    direction: Direction = attr.ib(default=Direction.ROUND_TRIP)

    def get_start_location(self) -> str:
        if self.src_location is not None:
            return self.src_location
        else:
            return self.src_hostname

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Connectivity":
        tmp: dict[str, Any] = deepcopy(d)
        tmp["disposition"] = Disposition.of(tmp["disposition"])
        tmp["flow"] = Flow.from_dict(tmp["flow"])
        if "direction" in tmp:
            tmp["direction"] = Direction(tmp["direction"])
        return Connectivity(**tmp)


@attr.s(frozen=True, kw_only=True)
class ConnectivityMatrix:
    """A connectivity matrix for multiple src/dst pairs, expressed as a list of :py:class:`Connectivity` objects"""

    SCHEMA: ClassVar = {
        "entries": {
            "type": "list",
            "schema": {"type": "dict", "schema": Connectivity.SCHEMA},
            "empty": False,
            "required": True,
        }
    }

    _entries: list[Connectivity] = attr.ib(factory=list)

    @property
    def entries(self) -> Sequence[Connectivity]:
        return self._entries

    def __iter__(self) -> Iterator[Connectivity]:
        return iter(self._entries)

    def __next__(self) -> Generator[Connectivity, None, None]:
        yield from self._entries

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ConnectivityMatrix":
        cls._validate_data(d)
        return ConnectivityMatrix(
            entries=[Connectivity.from_dict(c) for c in d["entries"]]
        )

    @classmethod
    def _validate_data(cls, d: dict[str, Any]) -> None:
        v = Validator()
        if not v.validate(d, cls.SCHEMA):
            raise ValueError(f"Invalid connectivity matrix: {v.errors}")
