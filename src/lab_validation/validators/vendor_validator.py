"""Abstract base class for vendor-specific network validation.

This module provides the VendorValidator abstract base class that defines the interface
for validating Batfish network analysis results against real network device data.
"""

from abc import ABC
from collections.abc import Mapping, Sequence
from typing import AbstractSet, Any

from lab_validation.validators.batfish_models.bgp_session import BgpSessionState
from lab_validation.validators.batfish_models.igp_adjacency import IgpAdjacency
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.ipsec import IpsecSession
from lab_validation.validators.batfish_models.isis import IsisInterfaceLevelTimers
from lab_validation.validators.batfish_models.routes import (
    BgpRibRoute,
    EvpnRibRoute,
    MainRibRoute,
)
from lab_validation.validators.batfish_models.runtime_data import NodeRuntimeData
from lab_validation.validators.batfish_models.undefined_references import (
    UndefinedReference,
)
from lab_validation.validators.batfish_models.unused_structures import (
    UnusedStructure,
)
from lab_validation.validators.batfish_models.vxlan import (
    EvpnL3Vni,
    VxlanVniProperties,
)


class ValidationError(Exception):
    """The exception we throw when validation fails.

    failures has one text per difference found. An error raised without them
    is a single failure, its message.
    """

    def __init__(self, message: str, failures: Sequence[str] | None = None) -> None:
        super().__init__(message)
        self.failures: list[str] = [message] if failures is None else list(failures)


class VendorValidator(ABC):
    """Abstract class for common vendor validator APIs."""

    def get_runtime_data(self) -> NodeRuntimeData:
        """Returns the runtime data for this node."""
        raise ValidationError("Not implemented")

    def validate_interface_properties(
        self,
        batfish_interfaces: Sequence[InterfaceProperties],
        vni_ifaces: AbstractSet[str],
    ) -> dict[Any, Any]:
        raise ValidationError("Not implemented")

    def validate_main_rib_routes(
        self, routes: Sequence[MainRibRoute]
    ) -> dict[Any, Any]:
        raise ValidationError("Not implemented")

    def validate_bgp_rib_routes(
        self, bgp_routes: Sequence[BgpRibRoute]
    ) -> dict[Any, Any]:
        raise ValidationError("Not implemented")

    def validate_evpn_rib_routes(
        self, evpn_routes: Sequence[EvpnRibRoute]
    ) -> dict[Any, Any]:
        # Batfish does not support EVPN in many vendors and we don't build many labs.
        # As soon as we add a lab for a given vendor, we will have to override this implementation.
        if not evpn_routes:
            return {}
        return {"Problem": "Time to implement EVPN validation"}

    def validate_bgp_sessions(
        self, sessions: Sequence[BgpSessionState]
    ) -> dict[Any, Any] | None:
        """Checks that each BGP session is established in Batfish if and only
        if it is on the device.

        Returns None when the vendor's validator does not implement the
        comparison or the lab has no device data for it; the test skips.
        """
        return None

    def validate_igp_adjacencies(
        self, adjacencies: Sequence[IgpAdjacency]
    ) -> dict[Any, Any] | None:
        """Checks that the OSPF and EIGRP adjacencies of the device and of
        Batfish are the same ones.

        Returns None when the vendor's validator does not implement the
        comparison or the lab has no device data for it; the test skips.
        """
        return None

    def validate_ipsec_sessions(
        self, sessions: Sequence[IpsecSession]
    ) -> dict[Any, Any] | None:
        """Checks that each IPsec tunnel is up in Batfish if and only if it is
        on the device.

        Returns None when the vendor's validator does not implement the
        comparison or the lab has no device data for it; the test skips.
        """
        return None

    def validate_vxlan_vni_properties(
        self, vnis: Sequence[VxlanVniProperties]
    ) -> dict[Any, Any] | None:
        """Compares each L2 VNI's BUM flood list with what the device reports.

        Returns None when the vendor's validator does not implement the
        comparison or the lab has no device data for it; the test skips.
        """
        return None

    def validate_vxlan_l3_vnis(
        self, vnis: Sequence[EvpnL3Vni]
    ) -> dict[Any, Any] | None:
        """Checks that Batfish has each L3 VNI the device reports, in the VRF
        the device associates it with.

        Returns None when the vendor's validator does not implement the
        comparison or the lab has no device data for it; the test skips.
        """
        return None

    def validate_undefined_references(
        self, references: Sequence[UndefinedReference]
    ) -> dict[Any, Any] | None:
        """Checks that each structure Batfish says is undefined is one the
        device does not have either.

        A device can define structures that its running configuration never
        shows (access lists the software provides, for one), so a reference
        to one is not an undefined reference on the device. Returns a failure
        per reference to a structure the device reports having, or None when
        the vendor's validator does not implement the comparison or the lab
        has no device data for it; the test skips.
        """
        return None

    def validate_unused_structures(
        self, structures: Sequence[UnusedStructure]
    ) -> dict[Any, Any] | None:
        """Checks that each structure Batfish says is unused is one the device
        does not use either.

        Returns a failure per structure the device reports using, or None
        when the vendor's validator does not implement the comparison or the
        lab has no device data for it; the test skips.
        """
        return None

    def validate_prefix_lists(
        self, batfish_lists: Mapping[str, frozenset[str]]
    ) -> dict[Any, Any] | None:
        """Compares the prefixes of each prefix-list (or prefix set) the
        device reports, IPv4 and IPv6, with those of Batfish's route filter
        lists of the same name. ``batfish_lists`` maps each name to its
        prefixes, written as ipaddress writes them.

        Returns None when the vendor's validator does not implement the
        comparison or the lab has no device data for it; the test skips.
        """
        return None

    def validate_isis_interface_timers(
        self, levels: Sequence[IsisInterfaceLevelTimers]
    ) -> dict[Any, Any] | None:
        """Compares the IS-IS hello interval and hold time of each interface
        level with what the device reports using.

        Returns None when the vendor's validator does not implement the
        comparison or the lab has no device data for it; the test skips.
        """
        return None
