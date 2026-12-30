from collections.abc import Sequence
from pathlib import Path
from typing import AbstractSet, Any

from pybatfish.datamodel import NextHopInterface

from lab_validation.parsers.asa.commands.bgp import parse_show_bgp
from lab_validation.parsers.asa.commands.interfaces import parse_show_interface
from lab_validation.parsers.asa.commands.route import parse_show_route
from lab_validation.parsers.asa.models.interfaces import AsaInterface
from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)
from lab_validation.validators.batfish_models.routes import BgpRibRoute, MainRibRoute
from lab_validation.validators.batfish_models.runtime_data import NodeRuntimeData

from .IosValidator import IosValidator
from .utils.validation_utils import match_pairs, matched_pairs_to_failures
from .vendor_validator import VendorValidator

# The lab's management interface. Batfish leaves it inactive and without
# routes, so it and the device's routes through it are not compared.
_MANAGEMENT_HARDWARE_NAME = "Management0/0"


class AsaValidator(VendorValidator):
    def __init__(self, device_path: Path) -> None:
        self.device_path: Path = device_path

    def get_runtime_data(self) -> NodeRuntimeData:
        return NodeRuntimeData()

    def validate_interface_properties(
        self,
        batfish_interfaces: Sequence[InterfaceProperties],
        vni_ifaces: AbstractSet[str],
    ) -> dict[Any, Any]:
        interfaces = self._get_interfaces()
        management = self._management_names(interfaces)
        device = {i.name: i for i in interfaces if i.name not in management}
        batfish = {i.name: i for i in batfish_interfaces if i.name not in management}

        diffs: dict[Any, Any] = {}
        for name in batfish.keys() - device.keys():
            diffs[name] = f"Extra interface in Batfish: {batfish[name]}"
        for name, iface in device.items():
            if name not in batfish:
                diffs[name] = f"Missing interface in Batfish: {iface}"
                continue
            diff = self._compare_interfaces(iface, batfish[name])
            if diff:
                diffs[name] = diff
        return diffs

    def validate_main_rib_routes(
        self, batfish_routes: Sequence[MainRibRoute]
    ) -> dict[Any, Any]:
        management = self._management_names(self._get_interfaces())
        routes = parse_show_route((self.device_path / "show_route.txt").read_text())
        matched_routes = match_pairs(
            [r for r in routes if r.next_hop_int not in management],
            [
                r
                for r in batfish_routes
                if not (
                    isinstance(r.next_hop, NextHopInterface)
                    and r.next_hop.interface in management
                )
            ],
            IosValidator._diff_routes_cost,
        )
        return matched_pairs_to_failures(matched_routes)

    def validate_bgp_rib_routes(
        self, bgp_routes: Sequence[BgpRibRoute]
    ) -> dict[Any, Any]:
        # The device's BGP table is empty, or parsing it raises.
        parse_show_bgp((self.device_path / "show_bgp.txt").read_text())
        return matched_pairs_to_failures(
            match_pairs([], bgp_routes, lambda device, batfish: [])
        )

    def _get_interfaces(self) -> Sequence[AsaInterface]:
        return parse_show_interface(
            (self.device_path / "show_interface.txt").read_text()
        )

    @staticmethod
    def _management_names(interfaces: Sequence[AsaInterface]) -> set[str]:
        return {
            i.name for i in interfaces if i.hardware_name == _MANAGEMENT_HARDWARE_NAME
        }

    @staticmethod
    def _compare_interfaces(
        iface: AsaInterface, batfish_iface: InterfaceProperties
    ) -> dict[str, str]:
        diff = {}
        if batfish_iface.active != iface.line_up:
            diff["active"] = f"Batfish: {batfish_iface.active}, ASA: {iface.line_up}"
        if batfish_iface.bandwidth != iface.bandwidth:
            diff["bandwidth"] = (
                f"Batfish: {batfish_iface.bandwidth}, ASA: {iface.bandwidth}"
            )
        prefixes = [] if iface.prefix is None else [iface.prefix]
        if batfish_iface.all_prefixes != prefixes:
            diff["ipv4 address"] = (
                f"Batfish: {batfish_iface.all_prefixes}, ASA: {prefixes}"
            )
        return diff
