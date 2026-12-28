"""Opt-in (--peripherals) motherboard, BIOS, NIC, audio, USB, COM/serial, camera & HID probe."""

from __future__ import annotations

import importlib.util
import sys
from typing import Any

from .models import as_list, run_powershell_json, safe_int, safe_str

_PERIPHERAL_CIM_SCRIPT = (
    "@{ "
    "baseboard = @(Get-CimInstance Win32_BaseBoard | "
    "Select-Object Manufacturer,Product,Version,SerialNumber); "
    "bios = @(Get-CimInstance Win32_BIOS | "
    "Select-Object Manufacturer,SMBIOSBIOSVersion,ReleaseDate,SerialNumber); "
    "network = @(Get-CimInstance Win32_NetworkAdapter -Filter 'PhysicalAdapter = True' | "
    "Select-Object Name,AdapterType,Speed,NetConnectionStatus,MACAddress); "
    "sound = @(Get-CimInstance Win32_SoundDevice | "
    "Select-Object Name,Manufacturer,Status); "
    "usb_controllers = @(Get-CimInstance Win32_USBController | "
    "Select-Object Name,Manufacturer,Status); "
    "usb_hubs = @(Get-CimInstance Win32_USBHub | "
    "Select-Object Name,Status); "
    "ports = @(Get-CimInstance Win32_PnPEntity -Filter \"PNPClass='Ports'\" | "
    "Select-Object Name,Manufacturer,Status); "
    "cameras = @(Get-CimInstance Win32_PnPEntity -Filter \"PNPClass='Camera' OR PNPClass='Image'\" | "
    "Select-Object Name,PNPClass,Manufacturer,Status) "
    "} | ConvertTo-Json -Depth 4 -Compress"
)


def _probe_optional_hid() -> list[dict[str, Any]]:
    if importlib.util.find_spec("hid") is None:
        return []
    out: list[dict[str, Any]] = []
    try:
        import hid  # type: ignore[import-not-found]

        for dev in hid.enumerate():
            out.append(
                {
                    "vendor_id": f"0x{int(dev.get('vendor_id', 0)):04x}",
                    "product_id": f"0x{int(dev.get('product_id', 0)):04x}",
                    "product": safe_str(dev.get("product_string")),
                    "manufacturer": safe_str(dev.get("manufacturer_string")),
                }
            )
    except Exception:  # noqa: BLE001
        return []
    return out[:64]


def probe_peripherals(*, timeout: int = 15) -> dict[str, Any]:
    """Collect attached peripheral hardware (motherboard, BIOS, NICs, USB, COM, cameras, HID)."""
    result: dict[str, Any] = {
        "baseboard": [],
        "bios": [],
        "network_adapters": [],
        "sound_devices": [],
        "usb_controllers": [],
        "usb_hubs": [],
        "serial_ports": [],
        "cameras": [],
        "hid_devices": [],
        "sources": [],
        "errors": [],
    }

    if sys.platform == "win32":
        data, err = run_powershell_json(_PERIPHERAL_CIM_SCRIPT, timeout=timeout)
        if err:
            result["errors"].append(err)
        bundle = data if isinstance(data, dict) else {}

        result["baseboard"] = [
            {
                "manufacturer": safe_str(b.get("Manufacturer")),
                "product": safe_str(b.get("Product")),
                "version": safe_str(b.get("Version")),
                "serialnumber": safe_str(b.get("SerialNumber")),
            }
            for b in as_list(bundle.get("baseboard"))
        ]
        result["bios"] = [
            {
                "manufacturer": safe_str(b.get("Manufacturer")),
                "version": safe_str(b.get("SMBIOSBIOSVersion")),
                "serialnumber": safe_str(b.get("SerialNumber")),
            }
            for b in as_list(bundle.get("bios"))
        ]
        for nic in as_list(bundle.get("network")):
            speed_bps = safe_int(nic.get("Speed"))
            # Ignore invalid sentinel uint64 values reported by disconnected adapters.
            link_mbps = round(speed_bps / 1_000_000, 1) if (speed_bps and speed_bps < 10**13) else None
            result["network_adapters"].append(
                {
                    "name": safe_str(nic.get("Name")),
                    "adapter_type": safe_str(nic.get("AdapterType")),
                    "link_mbps": link_mbps,
                    "macaddress": safe_str(nic.get("MACAddress")),
                }
            )
        result["sound_devices"] = [
            {"name": safe_str(s.get("Name")), "status": safe_str(s.get("Status"))}
            for s in as_list(bundle.get("sound"))
        ]
        result["usb_controllers"] = [
            {"name": safe_str(u.get("Name")), "status": safe_str(u.get("Status"))}
            for u in as_list(bundle.get("usb_controllers"))
        ]
        result["usb_hubs"] = [
            {"name": safe_str(u.get("Name")), "status": safe_str(u.get("Status"))}
            for u in as_list(bundle.get("usb_hubs"))
        ]
        result["serial_ports"] = [
            {"name": safe_str(p.get("Name")), "status": safe_str(p.get("Status"))}
            for p in as_list(bundle.get("ports"))
        ]
        result["cameras"] = [
            {
                "name": safe_str(c.get("Name")),
                "pnp_class": safe_str(c.get("PNPClass")),
                "status": safe_str(c.get("Status")),
            }
            for c in as_list(bundle.get("cameras"))
        ]
        if bundle:
            result["sources"].append("cim:peripherals_batch")

    hid_devs = _probe_optional_hid()
    if hid_devs:
        result["hid_devices"] = hid_devs
        result["sources"].append("hidapi")

    return result
