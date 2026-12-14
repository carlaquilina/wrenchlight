"""Control modules expected on an E70 X5 4.8i (N62B48, 2007-2010).

Addresses come from the usual E-series diagnostic address map. They are a
starting point, not gospel: a module scan asks every address and shows what
actually answers, so a wrong entry here only means a wrong label.
"verified" stays False until confirmed on the real car.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Module:
    address: int
    short: str
    name: str
    verified: bool = False


E70_MODULES: list[Module] = [
    Module(0x00, "JBE", "Junction box electronics"),
    Module(0x01, "ACSM", "Airbag / crash safety module"),
    Module(0x02, "SZL", "Steering column switch cluster"),
    Module(0x12, "DME", "Engine control (Bosch ME9.2, N62)"),
    Module(0x18, "EGS", "Automatic transmission (ZF 6HP)"),
    Module(0x19, "VTG", "Transfer case (xDrive)"),
    Module(0x1C, "LDM", "Longitudinal dynamics management"),
    Module(0x20, "RDC", "Tyre pressure monitoring"),
    Module(0x29, "DSC", "Dynamic stability control / ABS"),
    Module(0x2A, "EMF", "Electric parking brake"),
    Module(0x2E, "EDC", "Electronic damper control"),
    Module(0x38, "EHC", "Rear air suspension"),
    Module(0x40, "CAS", "Car access system"),
    Module(0x56, "FZD", "Roof function centre"),
    Module(0x5D, "KBM", "Body basic module"),
    Module(0x60, "KOMBI", "Instrument cluster"),
    Module(0x63, "CCC/CIC", "Head unit / navigation"),
    Module(0x64, "PDC", "Park distance control"),
    Module(0x6D, "SM", "Seat module"),
    Module(0x71, "AHM", "Trailer module"),
    Module(0x72, "FRM", "Footwell module (lights)"),
    Module(0x73, "CID", "Central information display"),
    Module(0x78, "IHKA", "Climate control"),
    Module(0xA0, "CIC", "Car information computer"),
]

BY_ADDRESS = {m.address: m for m in E70_MODULES}

DME = 0x12


def label(address: int) -> str:
    m = BY_ADDRESS.get(address)
    return "%s (0x%02X)" % (m.short, address) if m else "Unknown (0x%02X)" % address
