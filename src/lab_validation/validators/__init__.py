"""Vendor-specific validator implementations."""

import enum

from .A10AcosValidator import A10AcosValidator
from .AoscxValidator import AoscxValidator
from .AristaValidator import AristaValidator
from .AsaValidator import AsaValidator
from .CheckpointGaiaValidator import CheckpointGaiaValidator
from .CumulusFrrValidator import CumulusFrrValidator
from .FortiosValidator import FortiosValidator
from .FrrValidator import FrrValidator
from .IosValidator import IosValidator
from .IosXrValidator import IosXrValidator
from .JunosValidator import JunosValidator
from .NxosValidator import NxosValidator
from .PanosValidator import PanosValidator
from .SonicValidator import SonicValidator
from .SrosValidator import SrosValidator


class Vendor(enum.Enum):
    """Our codes for device vendors/platforms/OSes."""

    A10_ACOS = "a10_acos"
    AOSCX = "aoscx"
    ARISTA = "arista"
    CISCO_ASA = "asa"
    AWS = "aws"
    CHECKPOINTGAIA = "checkpoint_gw"
    CISCO_IOS = "ios"
    CISCO_IOS_XE = "iosxe"
    CISCO_NX = "nx"
    CISCO_XR = "iosxr"
    CUMULUS = "cumulus"
    FORTIGATE = "fortios"
    FRR = "frr"
    JUNOS = "junos"
    NOKIA_SROS = "sros"
    PALOALTO = "panos"
    SONIC = "sonic"
    UBUNTU = "ubuntu"

    def __str__(self) -> str:
        return str(self.value)


__all__ = [
    "A10AcosValidator",
    "AoscxValidator",
    "AristaValidator",
    "AsaValidator",
    "CheckpointGaiaValidator",
    "CumulusFrrValidator",
    "FortiosValidator",
    "FrrValidator",
    "IosValidator",
    "IosXrValidator",
    "JunosValidator",
    "NxosValidator",
    "PanosValidator",
    "SonicValidator",
    "SrosValidator",
    "Vendor",
]
