"""Installed compute, AI, HPC, virtualization & quantum runtime detection (hardened, concurrent)."""

from __future__ import annotations

import ctypes
import importlib.metadata
import importlib.util
import os
import platform
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .models import run_command_safe, safe_which

_CLI_PROBES: tuple[tuple[str, list[str]], ...] = (
    ("nvcc", ["nvcc", "--version"]),
    ("gcc", ["gcc", "--version"]),
    ("clang", ["clang", "--version"]),
    ("rustc", ["rustc", "--version"]),
    ("node", ["node", "--version"]),
    ("docker", ["docker", "--version"]),
    ("ollama", ["ollama", "--version"]),
    ("clinfo", ["clinfo", "--version"]),
)

_PACKAGE_MAP: tuple[tuple[str, str], ...] = (
    ("psutil", "psutil"),
    ("numpy", "numpy"),
    ("scipy", "scipy"),
    ("torch", "torch"),
    ("tensorflow", "tensorflow"),
    ("jax", "jax"),
    ("onnxruntime", "onnxruntime"),
    ("onnxruntime_directml", "onnxruntime-directml"),
    ("cupy", "cupy"),
    ("numba", "numba"),
    ("triton", "triton"),
    ("qiskit", "qiskit"),
    ("qiskit_aer", "qiskit-aer"),
    ("qiskit_ibm_runtime", "qiskit-ibm-runtime"),
    ("pennylane", "pennylane"),
    ("cirq", "cirq"),
    ("cudaq", "cuda-quantum"),
    ("cuquantum", "cuquantum"),
    ("hid", "hidapi"),
    ("usb", "pyusb"),
    ("wmi", "WMI"),
    ("comtypes", "comtypes"),
    ("cpuinfo", "py-cpuinfo"),
    ("pynvml", "nvidia-ml-py"),
)

# Presence-only boolean checks (NEVER read or emit secret values).
_ENV_SIGNAL_KEYS: tuple[str, ...] = (
    "CUDA_PATH",
    "CUDA_HOME",
    "ROCM_PATH",
    "QISKIT_IBM_TOKEN",
    "QISKIT_IBM_RUNTIME_TOKEN",
    "IBM_QUANTUM_TOKEN",
    "IBM_CLOUD_API_KEY",
    "HF_HOME",
    "LLAMA_CPP_DIR",
    "VIRTUAL_ENV",
    "CONDA_PREFIX",
)


def _probe_cli_version(name: str, argv: list[str], timeout: int = 5) -> dict[str, Any]:
    binary = safe_which(argv[0])
    if not binary:
        return {"installed": False, "version": None}
    rc, stdout, stderr = run_command_safe([binary, *argv[1:]], timeout=timeout)
    combined = ((stdout or "") + "\n" + (stderr or "")).strip()
    version: str | None = None
    if rc == 0 and combined:
        if name == "nvcc":
            m = re.search(r"release\s+([0-9]+\.[0-9]+)", combined, re.IGNORECASE)
            version = m.group(1) if m else combined.splitlines()[0].strip()[:80]
        else:
            version = combined.splitlines()[0].strip()[:80]
    return {"installed": True, "version": version}


def _probe_local_llama_runtimes() -> list[dict[str, Any]]:
    runtimes: list[dict[str, Any]] = []
    server_bin = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    cli_bin = "llama-cli.exe" if sys.platform == "win32" else "llama-cli"
    fit_bin = "llama-fit-params.exe" if sys.platform == "win32" else "llama-fit-params"

    has_path_server = bool(safe_which("llama-server"))
    has_path_cli = bool(safe_which("llama-cli"))
    has_path_fit = bool(safe_which("llama-fit-params"))
    if has_path_server or has_path_cli or has_path_fit:
        runtimes.append(
            {
                "name": "PATH",
                "has_server": has_path_server,
                "has_cli": has_path_cli,
                "has_fit_params": has_path_fit,
            }
        )

    llama_dir_env = os.environ.get("LLAMA_CPP_DIR")
    if not llama_dir_env:
        return runtimes

    base_dir = Path(llama_dir_env)
    if not base_dir.is_dir():
        return runtimes

    candidates: list[Path] = []
    if (base_dir / server_bin).is_file() or (base_dir / cli_bin).is_file() or (base_dir / fit_bin).is_file():
        candidates.append(base_dir)
    for entry in sorted(base_dir.iterdir()):
        if entry.is_dir() and entry.name.lower().startswith("llama"):
            candidates.append(entry)

    for entry in candidates:
        runtimes.append(
            {
                "name": entry.name,
                "has_server": (entry / server_bin).is_file(),
                "has_cli": (entry / cli_bin).is_file(),
                "has_fit_params": (entry / fit_bin).is_file(),
            }
        )
    return runtimes


def _probe_python_packages() -> dict[str, str | None]:
    found: dict[str, str | None] = {}
    for mod_name, dist_name in _PACKAGE_MAP:
        spec = None
        try:
            spec = importlib.util.find_spec(mod_name)
        except (ImportError, ValueError, ModuleNotFoundError):
            spec = None
        if spec is None:
            continue
        try:
            found[mod_name] = importlib.metadata.version(dist_name)
        except importlib.metadata.PackageNotFoundError:
            found[mod_name] = "installed"
    return found


def probe_runtimes(*, timeout: int = 5) -> dict[str, Any]:
    """Detect OS, Python runtime, compilers, containers/WSL, llama.cpp, and AI/Quantum packages."""
    cli_tools: dict[str, dict[str, Any]] = {}
    per_tool_timeout = max(1, min(timeout, 10))
    with ThreadPoolExecutor(max_workers=len(_CLI_PROBES)) as pool:
        futures = {name: pool.submit(_probe_cli_version, name, argv, per_tool_timeout) for name, argv in _CLI_PROBES}
        for name, _ in _CLI_PROBES:
            cli_tools[name] = futures[name].result()

    cli_tools["vulkaninfo"] = {"installed": bool(safe_which("vulkaninfo")), "version": None}
    cli_tools["wsl"] = {"installed": bool(safe_which("wsl")), "version": None}

    env_presence = {key: bool(os.environ.get(key)) for key in _ENV_SIGNAL_KEYS}
    try:
        qiskit_cfg_present = (Path.home() / ".qiskit" / "qiskit-ibm.json").is_file()
    except RuntimeError:
        qiskit_cfg_present = False
    env_presence["qiskit_ibm_config_present"] = qiskit_cfg_present

    return {
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "platform": platform.platform(),
        },
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "pointer_bits": ctypes.sizeof(ctypes.c_void_p) * 8,
            "executable": sys.executable,
            "in_venv": sys.prefix != sys.base_prefix,
        },
        "cli_tools": cli_tools,
        "local_llama_runtimes": _probe_local_llama_runtimes(),
        "python_packages": _probe_python_packages(),
        "env_signals_present": env_presence,
    }
