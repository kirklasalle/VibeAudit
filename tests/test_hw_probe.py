"""Comprehensive unit, adversarial security, DLP redaction, cross-platform & live host tests for VibeAudit."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

AUDIT_ROOT = Path(__file__).resolve().parents[1]
if str(AUDIT_ROOT) not in sys.path:
    sys.path.insert(0, str(AUDIT_ROOT))

from hw_probe.cli import (  # noqa: E402
    collect_all_errors,
    collect_hardware_profile,
    load_audit_protocol,
    main as probe_cli_main,
    render_markdown,
    run_interactive_start,
    vibe_audit_main,
)
from hw_probe.compute_advisor import build_compute_advisory, max_statevector_qubits  # noqa: E402
from hw_probe.models import (  # noqa: E402
    SCHEMA_VERSION,
    as_list,
    safe_float,
    safe_import_optional,
    safe_int,
    safe_which,
)
from hw_probe.probes_cpu import (  # noqa: E402
    _WIN32_PF_FEATURES,
    _parse_darwin_sysctl,
    _parse_linux_cpuinfo_text,
)
from hw_probe.probes_gpu import (  # noqa: E402
    _parse_darwin_displays_json,
    _parse_rocm_smi_json,
    decode_cuda_compute_capability,
    detect_wmi_4gb_cap_bug,
)
from hw_probe.probes_memory_storage import (  # noqa: E402
    _parse_darwin_memory,
    _parse_darwin_storage_json,
    _parse_lsblk_json,
    probe_memory,
)
from hw_probe.probes_runtimes import _probe_cli_version, _probe_local_llama_runtimes  # noqa: E402
from hw_probe.redaction import REDACTED_TOKEN, USER_HOME_TOKEN, redact_text, sanitize_profile  # noqa: E402


class TestVibeAuditCore(unittest.TestCase):
    # --- Models & Numeric Safety (CORR-01) ---

    def test_as_list_normalization(self) -> None:
        self.assertEqual(as_list(None), [])
        self.assertEqual(as_list({"a": 1}), [{"a": 1}])
        self.assertEqual(as_list([1, 2]), [1, 2])
        self.assertEqual(as_list("x"), ["x"])

    def test_safe_int_and_safe_float_reject_non_finite(self) -> None:
        self.assertIsNone(safe_int(float("nan")))
        self.assertIsNone(safe_int(float("inf")))
        self.assertIsNone(safe_int(float("-inf")))
        self.assertIsNone(safe_int("NaN"))
        self.assertIsNone(safe_int("inf"))
        self.assertEqual(safe_int(42.9), 42)
        self.assertIsNone(safe_int(True))

        self.assertIsNone(safe_float(float("nan")))
        self.assertIsNone(safe_float(float("inf")))
        self.assertIsNone(safe_float("NaN"))
        self.assertIsNone(safe_float("-Inf"))
        self.assertEqual(safe_float("3.5"), 3.5)
        # Ensure output is strictly RFC 8259 compliant.
        serialized = json.dumps({"v": safe_float("NaN")}, allow_nan=False)
        self.assertEqual(serialized, '{"v": null}')

    # --- Security Hardening (SEC-01, SEC-02) ---

    def test_safe_which_and_cli_probe_block_cwd_binary_hijack(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            if sys.platform == "win32":
                bait = Path(td) / "__fake_untrusted_tool__.bat"
                bait.write_text("@echo HIJACKED\r\n", encoding="utf-8")
                ps_bait = Path(td) / "powershell.exe"
                ps_bait.write_bytes(b"")
            else:
                bait = Path(td) / "__fake_untrusted_tool__"
                bait.write_text("#!/bin/sh\necho HIJACKED\n", encoding="utf-8")
                bait.chmod(0o755)

            orig_cwd = os.getcwd()
            try:
                os.chdir(td)
                with patch.dict(os.environ, {"PATH": f".{os.pathsep}{td}{os.pathsep}{os.environ.get('PATH', '')}"}):
                    self.assertIsNone(safe_which("__fake_untrusted_tool__"))
                    res = _probe_cli_version("__fake_untrusted_tool__", ["__fake_untrusted_tool__", "--version"])
                    self.assertEqual(res, {"installed": False, "version": None})
                    if sys.platform == "win32":
                        resolved_ps = safe_which("powershell")
                        if resolved_ps:
                            self.assertFalse(
                                os.path.abspath(resolved_ps).lower().startswith(os.path.abspath(td).lower())
                            )
            finally:
                os.chdir(orig_cwd)

    def test_safe_import_optional_blocks_cwd_module_hijack(self) -> None:
        mod_name = "_vibeaudit_trojan_mod_test_"
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / f"{mod_name}.py").write_text("raise RuntimeError('EXECUTED_UNTRUSTED_MODULE')\n", encoding="utf-8")
            orig_cwd = os.getcwd()
            orig_sys_path = list(sys.path)
            try:
                os.chdir(td)
                sys.path.insert(0, td)
                self.assertIsNone(safe_import_optional(mod_name))
            finally:
                os.chdir(orig_cwd)
                sys.path[:] = orig_sys_path
                sys.modules.pop(mod_name, None)

    # --- DLP Redaction Hardening (SEC-03) ---

    def test_redaction_scrubs_pem_bodies_embedded_macs_tokens_and_preserves_bools(self) -> None:
        fake_sk = "sk-proj-" + "A" * 28
        fake_hf = "hf_" + "B" * 30
        fake_gl = "glpat-" + "C" * 24
        fake_sts = "ASIA" + "D" * 16
        pem_block = "-----BEGIN RSA PRIVATE KEY-----\nMIIEowIBAAKCAQEASECRETBODY1234567890\n-----END RSA PRIVATE KEY-----"
        sample = {
            "serialnumber": "ABC123XYZ",
            "api_token_value": "opaque-secret-value",
            "env_signals_present": {"QISKIT_IBM_TOKEN": True, "IBM_CLOUD_API_KEY": False},
            "nested": {
                "macaddress": "00:1A:2B:3C:4D:5E",
                "embedded_mac": "Adapter Intel (00:1A:2B:3C:4D:5E) link down",
                "pci_bus_id": "00000000:01:00.0",
                "timestamp": "2026-12-28T21:14:43+00:00",
                "bios_uuid": "11111111-2222-3333-4444-555555555555",
                "path": r"C:\Users\alice\AppData\Local\Programs\Python\python.exe",
                "posix": "/home/alice/project",
                "root_path": "/root/.ssh/config",
                "pem": pem_block,
                "note": f"leaked {fake_sk} {fake_hf} {fake_gl} {fake_sts} Authorization: Bearer supersecret_opaque_123456",
                "safe": "NVIDIA GeForce GTX 1050 Ti",
            },
        }
        redacted = sanitize_profile(sample, redact=True)
        self.assertEqual(redacted["serialnumber"], REDACTED_TOKEN)
        self.assertEqual(redacted["api_token_value"], REDACTED_TOKEN)
        # Presence-only booleans MUST remain booleans!
        self.assertIs(redacted["env_signals_present"]["QISKIT_IBM_TOKEN"], True)
        self.assertIs(redacted["env_signals_present"]["IBM_CLOUD_API_KEY"], False)

        n = redacted["nested"]
        self.assertEqual(n["macaddress"], REDACTED_TOKEN)
        self.assertNotIn("00:1A:2B:3C:4D:5E", n["embedded_mac"])
        self.assertIn(REDACTED_TOKEN, n["embedded_mac"])
        # Non-MAC colon strings (PCI bus ID, ISO timestamp) must remain intact.
        self.assertEqual(n["pci_bus_id"], "00000000:01:00.0")
        self.assertEqual(n["timestamp"], "2026-12-28T21:14:43+00:00")
        self.assertEqual(n["bios_uuid"], REDACTED_TOKEN)
        self.assertNotIn("alice", n["path"].lower())
        self.assertIn(USER_HOME_TOKEN, n["path"])
        self.assertIn(USER_HOME_TOKEN, n["posix"])
        self.assertIn(USER_HOME_TOKEN, n["root_path"])
        # PEM body MUST be scrubbed completely.
        self.assertNotIn("MIIEowIBAAKCAQEASECRETBODY1234567890", n["pem"])
        self.assertEqual(n["pem"], REDACTED_TOKEN)
        for tok in (fake_sk, fake_hf, fake_gl, fake_sts, "supersecret_opaque_123456"):
            self.assertNotIn(tok, n["note"])
        self.assertEqual(n["safe"], "NVIDIA GeForce GTX 1050 Ti")

        raw = sanitize_profile(sample, redact=False)
        self.assertEqual(raw["serialnumber"], "ABC123XYZ")
        self.assertIn("alice", raw["nested"]["path"])

    # --- CPU & GPU Correctness (CORR-02, CORR-03, CORR-04, HW-01) ---

    def test_win32_pf_constants_and_cross_platform_cpu_parsers(self) -> None:
        self.assertEqual(_WIN32_PF_FEATURES["arm_neon"], 19)
        self.assertEqual(_WIN32_PF_FEATURES["arm_v8"], 29)
        self.assertEqual(_WIN32_PF_FEATURES["avx512f"], 41)
        self.assertEqual(_WIN32_PF_FEATURES["arm64_sve"], 46)

        arm64_cpuinfo = "Hardware : ARMv8\nFeatures : fp asimd evtstrm aes sve\n"
        parsed_arm = _parse_linux_cpuinfo_text(arm64_cpuinfo)
        self.assertTrue(parsed_arm["isa_flags"]["neon"])
        self.assertTrue(parsed_arm["isa_flags"]["sve"])

        mac_vals = {
            "machdep.cpu.brand_string": "Apple M3 Max",
            "hw.physicalcpu": "16",
            "hw.logicalcpu": "16",
            "hw.l2cachesize": str(16 * 1024 * 1024),
            "kern.hv_vmm_present": "0",
            "hw.optional.arm.FEAT_FP16": "1",
            "hw.optional.arm.FEAT_BF16": "1",
        }
        parsed_mac = _parse_darwin_sysctl(mac_vals)
        self.assertEqual(parsed_mac["name"], "Apple M3 Max")
        self.assertEqual(parsed_mac["physical_cores"], 16)
        self.assertEqual(parsed_mac["l2_cache_kb"], 16384)
        self.assertFalse(parsed_mac["hypervisor_present"])
        self.assertTrue(parsed_mac["isa_flags"]["arm_neon"])
        self.assertTrue(parsed_mac["isa_flags"]["arm_bf16"])

    def test_wmi_4gb_cap_bug_detection(self) -> None:
        dxgi_24g = [{"name": "NVIDIA GeForce RTX 4090", "dedicated_vram_mib": 24576, "is_software": False}]
        wmi_capped = [{"Name": "NVIDIA GeForce RTX 4090", "AdapterRAM": 4293918720}]
        self.assertTrue(detect_wmi_4gb_cap_bug(dxgi_24g, wmi_capped))

        dxgi_4g = [{"name": "NVIDIA GeForce GTX 1050 Ti", "dedicated_vram_mib": 4004, "is_software": False}]
        wmi_4g = [{"Name": "NVIDIA GeForce GTX 1050 Ti", "AdapterRAM": 4293918720}]
        self.assertFalse(detect_wmi_4gb_cap_bug(dxgi_4g, wmi_4g))

    def test_cuda_compute_capability_decoder_accuracy(self) -> None:
        pascal = decode_cuda_compute_capability("6.1")
        self.assertEqual(pascal["sm"], "sm_61")
        self.assertEqual(pascal["architecture"], "Pascal")
        self.assertFalse(pascal["tensor_cores"])

        unknown_88 = decode_cuda_compute_capability("8.8")
        self.assertNotEqual(unknown_88["architecture"], "Hopper")
        self.assertFalse(unknown_88["flash_attention_3"])

        hopper = decode_cuda_compute_capability("9.0")
        self.assertEqual(hopper["architecture"], "Hopper")
        self.assertTrue(hopper["flash_attention_3"])

        for cap in ("10.0", "10.3", "12.0"):
            bw = decode_cuda_compute_capability(cap)
            self.assertEqual(bw["architecture"], "Blackwell")
            self.assertTrue(bw["fp4_native"])
            self.assertFalse(bw["flash_attention_3"])
            self.assertTrue(bw["flash_attention_4_capable"])

    def test_rocm_and_apple_gpu_parsers(self) -> None:
        rocm_json = json.dumps(
            {
                "card0": {
                    "Card series": "AMD Instinct MI300X",
                    "VRAM Total Memory (B)": str(192 * 1024**3),
                    "VRAM Total Used Memory (B)": str(4 * 1024**3),
                }
            }
        )
        amd = _parse_rocm_smi_json(rocm_json)
        self.assertEqual(len(amd), 1)
        self.assertEqual(amd[0]["name"], "AMD Instinct MI300X")
        self.assertEqual(amd[0]["vram_total_mib"], 196608)

        mac_disp = json.dumps(
            {
                "SPDisplaysDataType": [
                    {
                        "sppci_model": "Apple M3 Max",
                        "spdisplays_vendor": "sppci_vendor_Apple",
                        "spdisplays_mtlgpufamilysupport": "spdisplays_metal3",
                        "sppci_cores": "40",
                    }
                ]
            }
        )
        mac_gpus = _parse_darwin_displays_json(mac_disp)
        self.assertEqual(len(mac_gpus), 1)
        self.assertTrue(mac_gpus[0]["unified_memory"])
        self.assertEqual(mac_gpus[0]["cores"], 40)

    # --- Memory, Storage & Compute Advisor (CORR-06, CORR-07, CORR-08, HW-02) ---

    def test_darwin_memory_and_cross_platform_storage_parsers(self) -> None:
        vm_stat = (
            "Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
            "Pages free:                              100000.\n"
            "Pages inactive:                          200000.\n"
            "Pages speculative:                        50000.\n"
        )
        mem = _parse_darwin_memory(str(64 * 1024**3), vm_stat, "total = 2048.00M  used = 512.00M  free = 1536.00M")
        self.assertEqual(mem["total_gib"], 64.0)
        self.assertGreater(mem["available_bytes"], 0)
        self.assertEqual(mem["pagefile_total_gib"], 2.0)

        lsblk_json = json.dumps(
            {
                "blockdevices": [
                    {"name": "nvme0n1", "model": "Samsung 990 PRO", "size": 2000398934016, "rota": False, "tran": "nvme"},
                    {"name": "loop0", "model": None, "size": 1048576, "rota": False, "tran": None},
                ]
            }
        )
        linux_disks = _parse_lsblk_json(lsblk_json)
        self.assertEqual(len(linux_disks), 1)
        self.assertEqual(linux_disks[0]["bus_type"], "NVMe")
        self.assertEqual(linux_disks[0]["media_type"], "SSD")

        mac_stor = json.dumps(
            {"SPNVMeDataType": [{"_items": [{"device_model": "APPLE SSD AP1024Z", "size_in_bytes": 1000555581440}]}]}
        )
        mac_disks = _parse_darwin_storage_json(mac_stor)
        self.assertEqual(len(mac_disks), 1)
        self.assertEqual(mac_disks[0]["bus_type"], "NVMe")

    def test_dimm_channel_heuristic_does_not_overcount_bank_slots(self) -> None:
        cim_4dimm_banks = {
            "memory_dimms": [
                {"Manufacturer": "G.Skill", "Capacity": 16 * 1024**3, "ConfiguredClockSpeed": 3200, "SMBIOSMemoryType": 26, "DeviceLocator": f"DIMM {i+1}", "BankLabel": f"BANK {i}", "DataWidth": 64, "TotalWidth": 64}
                for i in range(4)
            ]
        }
        mem_res = probe_memory(cim_bundle=cim_4dimm_banks)
        self.assertEqual(mem_res["estimated_channels"], 2)
        self.assertEqual(mem_res["estimated_peak_bandwidth_gbs"], 51.2)

    def test_compute_advisor_dynamic_status_and_vendor_neutral_gpu(self) -> None:
        gib = 1024**3
        self.assertEqual(max_statevector_qubits(int(32 * gib * 0.75), 16), 30)
        self.assertEqual(max_statevector_qubits(int(32 * gib * 0.75), 8), 31)

        a100_profile = {
            "cpu": {"physical_cores": 32, "logical_processors": 64, "isa_flags": {"avx2": True, "avx512f": True}},
            "memory": {"total_bytes": 256 * gib, "available_bytes": 240 * gib, "total_gib": 256.0},
            "storage": {"physical_disks": [{"bus_type": "NVMe"}], "has_nvme": True, "has_ssd": True},
            "runtimes": {"os": {"system": "Linux"}, "python_packages": {"qiskit": "1.0.0"}},
            "gpu": {
                "nvidia_gpus": [
                    {
                        "name": "NVIDIA A100-SXM4-80GB",
                        "vram_total_mib": 81920,
                        "vram_free_mib": 80000,
                        "capabilities": decode_cuda_compute_capability("8.0"),
                    }
                ],
                "dxgi_adapters": [],
            },
        }
        a100_adv = build_compute_advisory(a100_profile)
        self.assertIn("High-capacity", a100_adv["tiers"]["local_cpu_gpu"]["status"])
        self.assertFalse(a100_adv["tiers"]["colab_kaggle_gpu"]["escalation_likely_for_modern_ml"])
        self.assertFalse(a100_adv["tiers"]["paid_cloud_gpu"]["escalation_likely_for_bf16_training"])

        mi300x_profile = {
            "cpu": {"physical_cores": 64, "logical_processors": 128, "isa_flags": {"avx2": True, "avx512f": True}},
            "memory": {"total_bytes": 512 * gib, "available_bytes": 480 * gib, "total_gib": 512.0},
            "storage": {"physical_disks": [{"bus_type": "NVMe"}], "has_nvme": True, "has_ssd": True},
            "runtimes": {"os": {"system": "Linux"}, "python_packages": {}},
            "gpu": {
                "nvidia_gpus": [],
                "amd_gpus": [{"name": "AMD Instinct MI300X", "vendor": "AMD", "vram_total_mib": 196608, "rocm": True}],
                "dxgi_adapters": [],
            },
        }
        mi_adv = build_compute_advisory(mi300x_profile)
        self.assertIn("High-capacity", mi_adv["tiers"]["local_cpu_gpu"]["status"])
        self.assertIsNone(mi_adv["local_gpu_envelope"]["tensor_cores"])
        self.assertFalse(mi_adv["tiers"]["colab_kaggle_gpu"]["escalation_likely_for_modern_ml"])
        self.assertFalse(mi_adv["tiers"]["paid_cloud_gpu"]["escalation_likely_for_bf16_training"])

    # --- Portable Runtime Discovery & Unified CLI (ARCH-01, ARCH-03) ---

    def test_portable_llama_runtime_discovery(self) -> None:
        server_name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
        with tempfile.TemporaryDirectory() as tmp:
            sub = Path(tmp) / "llama-b1234"
            sub.mkdir()
            (sub / server_name).write_bytes(b"")
            with patch.dict(os.environ, {"LLAMA_CPP_DIR": tmp}):
                found = _probe_local_llama_runtimes()
        matches = [r for r in found if r["name"] == "llama-b1234"]
        self.assertEqual(len(matches), 1)
        self.assertTrue(matches[0]["has_server"])
        self.assertFalse(matches[0]["has_fit_params"])

    def test_cli_timeout_validation_markdown_errors_and_protocol_loader(self) -> None:
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
            probe_cli_main(["--timeout", "0"])
        self.assertNotEqual(ctx.exception.code, 0)

        fake_prof = {"schema_version": SCHEMA_VERSION, "errors": ["top failure"], "gpu": {"errors": ["gpu failure"]}}
        errs = collect_all_errors(fake_prof)
        self.assertEqual(len(errs), 2)
        md = render_markdown(fake_prof)
        self.assertIn("## Probe Warnings & Errors", md)
        self.assertIn("gpu: gpu failure", md)

        proto = load_audit_protocol()
        self.assertIn("Stage 0.0", proto)
        self.assertIn("VibeEngineering", proto)
        self.assertIn("VibeCoding", proto)
        self.assertLess(proto.index("Stage 0.0"), proto.index("### Stage 0 —"))
        self.assertIn("Mode 1", proto)
        self.assertIn("Mode 2", proto)
        self.assertIn("Mode 3", proto)
        self.assertIn("Stage 1.5", proto)

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = vibe_audit_main(["doctor"])
        self.assertEqual(rc, 0)
        self.assertIn("[PASS] cwd_binary_isolation", buf.getvalue())
        self.assertIn("[PASS] dlp_redaction", buf.getvalue())

    def test_interactive_start_vibeengineering_and_vibecoding_tracks(self) -> None:
        # Track A: VibeEngineering (asks opening gate immediately, then technical Q1-Q3)
        eng_answers = iter(["1", "2", "Ship public v1.1 safely", "hybrid", "trusted", "public"])
        eng_out = io.StringIO()
        eng_res = run_interactive_start(
            run_probe=False,
            input_fn=lambda _p: next(eng_answers),
            output_stream=eng_out,
        )
        self.assertEqual(eng_res["track"], "VibeEngineering")
        self.assertEqual(eng_res["mode"], "2")
        self.assertEqual(eng_res["goal"], "Ship public v1.1 safely")
        self.assertEqual(eng_res["trust"], "trusted")
        self.assertIn("Before we begin, how would you like to work together today?", eng_out.getvalue())
        self.assertIn("[1] VibeEngineering", eng_out.getvalue())
        self.assertIn("[2] VibeCoding", eng_out.getvalue())

        # Track B: VibeCoding (plain-English brainstorm + scaffold commitment + --out write)
        vc_answers = iter(["2", "Build a local AI study app", "spot", "auth.py", "2", "yes", "private"])
        vc_out = io.StringIO()
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "kickoff.md"
            vc_res = run_interactive_start(
                run_probe=False,
                out_path=str(out_file),
                input_fn=lambda _p: next(vc_answers),
                output_stream=vc_out,
            )
            written = out_file.read_text(encoding="utf-8")
        self.assertEqual(vc_res["track"], "VibeCoding")
        self.assertEqual(vc_res["mode"], "3B")
        self.assertEqual(vc_res["acute_target"], "auth.py")
        self.assertEqual(vc_res["trust"], "trusted")
        self.assertIn("VibeCoding Scaffold Commitment", written)
        self.assertIn("Build a local AI study app", written)

    def test_live_host_smoke_profile_and_markdown(self) -> None:
        profile = collect_hardware_profile(include_peripherals=False, redact=True, timeout=15)
        self.assertEqual(profile["schema_version"], SCHEMA_VERSION)
        self.assertTrue(profile["redacted"])
        self.assertGreater(profile["cpu"].get("logical_processors") or 0, 0)
        self.assertGreater(profile["memory"].get("total_bytes") or 0, 0)
        self.assertIn("compute_advisory", profile)
        serialized = json.dumps(profile, allow_nan=False).lower()
        home_str = str(Path.home()).lower()
        self.assertNotIn(home_str, serialized)
        self.assertNotIn(home_str.replace("\\", "\\\\"), serialized)
        self.assertNotIn(home_str.replace("\\", "/"), serialized)
        md = render_markdown(profile)
        self.assertIn("# Host Compute & Hardware Envelope Report", md)
        self.assertIn("IBM Quantum QPU", md)


if __name__ == "__main__":
    unittest.main()
