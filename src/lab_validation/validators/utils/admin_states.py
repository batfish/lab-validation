"""Comparison of the admin state of an interface with Batfish's."""

from lab_validation.validators.batfish_models.interface_properties import (
    InterfaceProperties,
)


def compare_admin_state(
    device_admin_up: bool, batfish: InterfaceProperties
) -> dict[str, str]:
    """Fails an interface that is shut down on one side only.

    `active` does not show this: Batfish deactivates an interface whose line is
    down, and a port that is shut down has its line down. An interface with no
    admin state from Batfish passes.
    """
    if batfish.admin_up is None or batfish.admin_up == device_admin_up:
        return {}
    return {
        "admin_up": f"Batfish: {batfish.admin_up}, device: {device_admin_up}",
    }
