"""Opt-in (--peripherals) motherboard, BIOS, NIC, audio, USB, COM/serial, camera & HID probe."""

from __future__ import annotations

import json
import sys
from typing import Any

from .models import as_list, run_command_safe, run_powershell_json, safe_import_optional, safe_int, safe_str, safe_which

_MAX_HID_DEVICES = 64

_PERIPHERAL_CIM_SCRIPT = (
    "$errs = @(); "
    "function SafeCim([scriptblock]$sb, [string]$label) { "
    "try { return @(& $sb) } catch { $script:errs += ($label + ': ' + $_.Exception.Message); return @() } }; "
    "@{ "
    "baseboard = (SafeCim { Get-CimInstance Win32_BaseBoard -ErrorAction Stop | "
    "Select-Object Manufacturer,Product,Version,SerialNumber } 'Win32_BaseBoard'); "
    "bios = (SafeCim { Get-CimInstance Win32_BIOS -ErrorAction Stop | "
    "Select-Object Manufacturer,SMBIOSBIOSVersion,ReleaseDate,SerialNumber } 'Win32_BIOS'); "
    "network = (SafeCim { Get-CimInstance Win32_NetworkAdapter -Filter 'PhysicalAdapter = True' -ErrorAction Stop | "
    "Select-Object Name,AdapterType,Speed,NetConnectionStatus,MACAddress } 'Win32_NetworkAdapter'); "
    "sound = (SafeCim { Get-CimInstance Win32_SoundDevice -ErrorAction Stop | "
    "Select-Object Name,Manufacturer,Status } 'Win32_SoundDevice'); "
    "usb_controllers = (SafeCim { Get-CimInstance Win32_USBController -ErrorAction Stop | "
    "Select-Object Name,Manufacturer,Status } 'Win32_USBController'); "
    "usb_hubs = (SafeCim { Get-CimInstance Win32_USBHub -ErrorAction Stop | "
    "Select-Object Name,Status } 'Win32_USBHub'); "
    "ports = (SafeCim { Get-CimInstance Win32_PnPEntity -Filter \"PNPClass='Ports'\" -ErrorAction Stop | "
    "Select-Object Name,Manufacturer,Status } 'Win32_PnPEntity:Ports'); "
    "cameras = (SafeCim { Get-CimInstance Win32_PnPEntity -Filter \"PNPClass='Camera' OR PNPClass='Image'\" -ErrorAction Stop | "
    "Select-Object Name,PNPClass,Manufacturer,Status } 'Win32_PnPEntity:Camera'); "
    "cim_errors = $errs "
    "} | ConvertTo-Json -Depth 4 -Compress"
)


def _probe_optional_hid() -> tuple[list[dict[str, Any]], bool]:
    hid = safe_import_optional("hid")
    if hid is None:
        return [], False
    out: list[dict[str, Any]] = []
    try:
        all_devs = list(hid.enumerate())
        truncated = len(all_devs) > _MAX_HID_DEVICES
        for dev in all_devs[:_MAX_HID_DEVICES]:
            out.append(
                {
                    "vendor_id": f"0x{int(dev.get('vendor_id', 0)):04x}",
                    "product_id": f"0x{int(dev.get('product_id', 0)):04x}",
                    "product": safe_str(dev.get("product_string")),
                    "manufacturer": safe_str(dev.get("manufacturer_string")),
                }
            )
        return out, truncated
    except Exception:  # noqa: BLE001
        return [], False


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
        "hid_truncated": False,
        "sources": [],
        "errors": [],
    }

    if sys.platform == "win32":
        data, err = run_powershell_json(_PERIPHERAL_CIM_SCRIPT, timeout=timeout)
        if err:
            result["errors"].append(err)
        bundle = data if isinstance(data, dict) else {}
        for cim_err in as_list(bundle.get("cim_errors")):
            msg = safe_str(cim_err)
            if msg:
                result["errors"].append(msg)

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
    elif sys.platform.startswith("linux"):
        lsusb = safe_which("lsusb")
        if lsusb:
            rc, out, _ = run_command_safe([lsusb], timeout=min(timeout, 8))
            if rc == 0 and out.strip():
                result["usb_hubs"] = [
                    {"name": line.strip(), "status": "OK"} for line in out.splitlines() if line.strip()
                ][:64]
                result["sources"].append("cli:lsusb")
    elif sys.platform == "darwin":
        sp = safe_which("system_profiler")
        if sp:
            rc, out, _ = run_command_safe([sp, "SPUSBDataType", "-json"], timeout=min(timeout, 8))
            if rc == 0 and out.strip():
                try:
                    usb_data = json.loads(out)
                    for bus in as_list(usb_data.get("SPUSBDataType") if isinstance(usb_data, dict) else None):
                        if isinstance(bus, dict):
                            result["usb_controllers"].append(
                                {"name": safe_str(bus.get("_name")) or "USB Bus", "status": "OK"}
                            )
                    if result["usb_controllers"]:
                        result["sources"].append("darwin:system_profiler")
                except json.JSONDecodeError:
                    pass

    hid_devs, hid_truncated = _probe_optional_hid()
    result["hid_truncated"] = hid_truncated
    if hid_devs:
        result["hid_devices"] = hid_devs
        result["sources"].append("hidapi")

    return result
