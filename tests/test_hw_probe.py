"""Unit, schema, redaction, compute-advisor & live host smoke tests for hw_probe."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

AUDIT_ROOT = Path(__file__).resolve().parents[1]
if str(AUDIT_ROOT) not in sys.path:
    sys.path.insert(0, str(AUDIT_ROOT))

from hw_probe.cli import collect_hardware_profile, render_markdown  # noqa: E402
from hw_probe.compute_advisor import build_compute_advisory, max_statevector_qubits  # noqa: E402
from hw_probe.models import SCHEMA_VERSION, as_list  # noqa: E402
from hw_probe.probes_gpu import decode_cuda_compute_capability, detect_wmi_4gb_cap_bug  # noqa: E402
from hw_probe.probes_runtimes import _probe_local_llama_runtimes  # noqa: E402
from hw_probe.redaction import REDACTED_TOKEN, USER_HOME_TOKEN, sanitize_profile  # noqa: E402


class TestHwProbe(unittest.TestCase):
    def test_as_list_normalization(self) -> None:
        self.assertEqual(as_list(None), [])
        self.assertEqual(as_list({"a": 1}), [{"a": 1}])
        self.assertEqual(as_list([1, 2]), [1, 2])
        self.assertEqual(as_list("x"), ["x"])

    def test_wmi_4gb_cap_bug_detection(self) -> None:
        dxgi_24g = [
            {
                "name": "NVIDIA GeForce RTX 4090",
                "dedicated_vram_mib": 24576,
                "is_software": False,
            }
        ]
        wmi_capped = [{"Name": "NVIDIA GeForce RTX 4090", "AdapterRAM": 4293918720}]
        self.assertTrue(detect_wmi_4gb_cap_bug(dxgi_24g, wmi_capped))

        dxgi_4g = [
            {
                "name": "NVIDIA GeForce GTX 1050 Ti",
                "dedicated_vram_mib": 4004,
                "is_software": False,
            }
        ]
        wmi_4g = [{"Name": "NVIDIA GeForce GTX 1050 Ti", "AdapterRAM": 4293918720}]
        self.assertFalse(detect_wmi_4gb_cap_bug(dxgi_4g, wmi_4g))

        dxgi_sw = [{"name": "Microsoft Basic Render Driver", "dedicated_vram_mib": 32768, "is_software": True}]
        self.assertFalse(detect_wmi_4gb_cap_bug(dxgi_sw, [{"Name": "Microsoft Basic Render Driver", "AdapterRAM": 0}]))

    def test_cuda_compute_capability_decoder(self) -> None:
        pascal = decode_cuda_compute_capability("6.1")
        self.assertEqual(pascal["sm"], "sm_61")
        self.assertEqual(pascal["architecture"], "Pascal")
        self.assertFalse(pascal["tensor_cores"])
        self.assertFalse(pascal["fp16_fast"])
        self.assertFalse(pascal["bf16_native"])
        self.assertFalse(pascal["flash_attention_2"])

        turing = decode_cuda_compute_capability("7.5")
        self.assertEqual(turing["architecture"], "Turing")
        self.assertTrue(turing["tensor_cores"])
        self.assertTrue(turing["fp16_fast"])
        self.assertFalse(turing["bf16_native"])
        self.assertFalse(turing["flash_attention_2"])

        ampere = decode_cuda_compute_capability("8.0")
        self.assertEqual(ampere["architecture"], "Ampere")
        self.assertTrue(ampere["bf16_native"])
        self.assertTrue(ampere["tf32_native"])
        self.assertTrue(ampere["flash_attention_2"])
        self.assertFalse(ampere["fp8_native"])

        ada = decode_cuda_compute_capability("8.9")
        self.assertEqual(ada["architecture"], "Ada Lovelace")
        self.assertTrue(ada["fp8_native"])
        self.assertFalse(ada["flash_attention_3"])

        hopper = decode_cuda_compute_capability("9.0")
        self.assertEqual(hopper["architecture"], "Hopper")
        self.assertTrue(hopper["fp8_native"])
        self.assertTrue(hopper["flash_attention_3"])

        blackwell = decode_cuda_compute_capability("12.0")
        self.assertEqual(blackwell["architecture"], "Blackwell")
        self.assertTrue(blackwell["fp4_native"])

    def test_redaction_scrubs_sensitive_fields_and_paths(self) -> None:
        fake_secret = "sk-proj-" + "A" * 28
        sample = {
            "serialnumber": "ABC123XYZ",
            "nested": {
                "macaddress": "00:1A:2B:3C:4D:5E",
                "bios_uuid": "11111111-2222-3333-4444-555555555555",
                "path": r"C:\Users\alice\AppData\Local\Programs\Python\python.exe",
                "posix": "/home/alice/project",
                "note": f"leaked {fake_secret}",
                "safe": "NVIDIA GeForce GTX 1050 Ti",
            },
        }
        redacted = sanitize_profile(sample, redact=True)
        self.assertEqual(redacted["serialnumber"], REDACTED_TOKEN)
        self.assertEqual(redacted["nested"]["macaddress"], REDACTED_TOKEN)
        self.assertEqual(redacted["nested"]["bios_uuid"], REDACTED_TOKEN)
        self.assertNotIn("alice", redacted["nested"]["path"].lower())
        self.assertIn(USER_HOME_TOKEN, redacted["nested"]["path"])
        self.assertIn(USER_HOME_TOKEN, redacted["nested"]["posix"])
        self.assertNotIn(fake_secret, redacted["nested"]["note"])
        self.assertEqual(redacted["nested"]["safe"], "NVIDIA GeForce GTX 1050 Ti")

        raw = sanitize_profile(sample, redact=False)
        self.assertEqual(raw["serialnumber"], "ABC123XYZ")
        self.assertIn("alice", raw["nested"]["path"])

    def test_quantum_statevector_and_compute_advisor(self) -> None:
        gib = 1024**3
        # 32 GiB * 0.75 = 24 GiB -> 24 GiB / 16 B = 1.5 * 2^30 -> floor(log2) = 30 qubits (complex128)
        self.assertEqual(max_statevector_qubits(int(32 * gib * 0.75), 16), 30)
        self.assertEqual(max_statevector_qubits(int(32 * gib * 0.75), 8), 31)
        self.assertEqual(max_statevector_qubits(0, 16), 0)

        pascal_profile = {
            "cpu": {"physical_cores": 4, "logical_processors": 4, "isa_flags": {"avx2": True, "avx512f": False}},
            "memory": {
                "total_bytes": 32 * gib,
                "available_bytes": 20 * gib,
                "total_gib": 32.0,
                "estimated_peak_bandwidth_gbs": 25.6,
            },
            "storage": {"has_nvme": False, "has_ssd": True},
            "runtimes": {"os": {"system": "Windows"}, "python_packages": {}},
            "gpu": {
                "nvidia_gpus": [
                    {
                        "name": "NVIDIA GeForce GTX 1050 Ti",
                        "vram_total_mib": 4096,
                        "vram_free_mib": 3400,
                        "capabilities": decode_cuda_compute_capability("6.1"),
                    }
                ],
                "dxgi_adapters": [],
            },
        }
        adv = build_compute_advisory(pascal_profile)
        self.assertEqual(adv["local_gpu_envelope"]["vram_safe_active_mib"], 3072)
        self.assertTrue(adv["tiers"]["colab_kaggle_gpu"]["escalation_likely_for_modern_ml"])
        self.assertTrue(adv["tiers"]["paid_cloud_gpu"]["escalation_likely_for_bf16_training"])
        qpu_ceil = adv["tiers"]["ibm_quantum_qpu"]["local_classical_statevector_ceiling"]
        self.assertEqual(qpu_ceil["ram_complex128_qubits_total_75pct"], 30)

        a100_profile = {
            "cpu": {"physical_cores": 32, "logical_processors": 64, "isa_flags": {"avx2": True, "avx512f": True}},
            "memory": {"total_bytes": 256 * gib, "available_bytes": 240 * gib, "total_gib": 256.0},
            "storage": {"has_nvme": True, "has_ssd": True},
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
        self.assertEqual(a100_adv["local_gpu_envelope"]["wddm_reserve_mib"], 0)
        self.assertFalse(a100_adv["tiers"]["colab_kaggle_gpu"]["escalation_likely_for_modern_ml"])
        self.assertFalse(a100_adv["tiers"]["paid_cloud_gpu"]["escalation_likely_for_bf16_training"])
        self.assertTrue(a100_adv["tiers"]["ibm_quantum_qpu"]["qiskit_stack_detected"])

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

    def test_live_host_smoke_profile_and_markdown(self) -> None:
        profile = collect_hardware_profile(include_peripherals=False, redact=True, timeout=15)
        self.assertEqual(profile["schema_version"], SCHEMA_VERSION)
        self.assertTrue(profile["redacted"])
        self.assertGreater(profile["cpu"].get("logical_processors") or 0, 0)
        self.assertGreater(profile["memory"].get("total_bytes") or 0, 0)
        self.assertIn("compute_advisory", profile)
        serialized = json.dumps(profile).lower()
        home_str = str(Path.home()).lower()
        self.assertNotIn(home_str, serialized)
        self.assertNotIn(home_str.replace("\\", "\\\\"), serialized)
        self.assertNotIn(home_str.replace("\\", "/"), serialized)
        md = render_markdown(profile)
        self.assertIn("# Host Compute & Hardware Envelope Report", md)
        self.assertIn("IBM Quantum QPU", md)


if __name__ == "__main__":
    unittest.main()
