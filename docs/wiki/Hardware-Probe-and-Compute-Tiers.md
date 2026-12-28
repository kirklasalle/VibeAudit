# Hardware Probe & Compute Tiers

`hw_probe` is VibeAudit's pure-stdlib Python ≥3.10 telemetry and placement engine. It measures exact host silicon and maps workloads across **Local CPU/GPU**, **Colab/Kaggle**, **Paid Cloud GPU**, **Paid High-Core/High-RAM Cloud CPU**, and **IBM Quantum QPU vs. Classical Simulators**.

## Cross-Platform Capability Matrix

| Subsystem | Windows | Linux | macOS |
|---|---|---|---|
| **CPU & ISA** | `IsProcessorFeaturePresent` (`PF_ARM_NEON=19`, `PF_ARM_V8=29`, `AVX2=40`, `AVX-512F=41`, `SVE=46`) + CIM | `/proc/cpuinfo` (`asimd`→`neon`, `AVX2`/`AVX-512`/`AMX`) + `lscpu -J` (`LC_ALL=C`) | `sysctl` (cores, L2/L3, clock, HV, x86 & Apple ARM ISA) |
| **GPU & VRAM** | Pure-`ctypes` 64-bit DXGI 1.1 (flags WMI 4 GiB cap bug) + concurrent `nvidia-smi` + Vulkan + NPU | Concurrent `nvidia-smi` + AMD `rocm-smi`/`amd-smi` + Vulkan | `system_profiler SPDisplaysDataType` (Apple Silicon unified memory + discrete) |
| **Memory** | `GlobalMemoryStatusEx` + CIM DIMMs/DDR/ECC/BW | `/proc/meminfo` | `sysctl hw.memsize` + `vm_stat` + `vm.swapusage` |
| **Storage** | CIM `MSFT_PhysicalDisk` + `Win32_LogicalDisk` | `lsblk -J` + `/sys/block` fallback + `shutil.disk_usage` | `system_profiler SPNVMeDataType/SPSerialATADataType` + `shutil.disk_usage` |
| **Peripherals (`--peripherals`)** | CIM (baseboard, BIOS, NICs, audio, USB, COM, cameras) + optional `hidapi` | `lsusb` + optional `hidapi` | `system_profiler SPUSBDataType` + optional `hidapi` |

## Solving the Win32 32-Bit WMI 4 GiB VRAM Overflow

Windows' legacy `Win32_VideoController.AdapterRAM` field is a 32-bit unsigned integer that overflows/caps at `4,293,918,720` bytes (~4 GiB) on modern 8–80 GB GPUs. `hw_probe` calls `dxgi.dll!CreateDXGIFactory1` → `IDXGIFactory1::EnumAdapters1` → `IDXGIAdapter1::GetDesc1` directly via `ctypes` to read 64-bit `DedicatedVideoMemory`, flags `wmi_4gb_cap_bug_detected`, and warns automatically if invoked under 32-bit Python.

## NVIDIA CUDA SM Precision Matrix

`decode_cuda_compute_capability()` maps exact `(major, minor)` compute capabilities to architecture and matrix capabilities:

| Compute Cap | Architecture | Tensor Cores | FP16 Fast | BF16 / TF32 | FP8 | FP4 | FlashAttention |
|---|---|---:|---:|---:|---:|---:|---|
| `6.1` | Pascal | No | No (1/64) | No | No | No | None |
| `7.0` | Volta | Gen 1 | Yes | No | No | No | None |
| `7.5` | Turing | Gen 2 | Yes | No | No | No | None |
| `8.0 / 8.6 / 8.7` | Ampere | Gen 3 | Yes | Yes | No | No | FA2 |
| `8.9` | Ada Lovelace | Gen 4 | Yes | Yes | Yes | No | FA2 |
| `9.0` | Hopper | Gen 4 | Yes | Yes | Yes | No | FA2, **FA3** |
| `10.x / 12.x` | Blackwell | Gen 5 | Yes | Yes | Yes | Yes | FA2, **FA4-Capable** *(raw Hopper FA3 unsupported)* |

Non-NVIDIA GPUs (AMD ROCm, Apple Silicon unified memory, Intel DXGI) report `null` for CUDA-specific flags rather than misleading `false`, preventing false cloud escalation on high-memory GPUs such as AMD MI300X or Apple M-series Max/Ultra.

## Dense Quantum Statevector & IBM QPU Sizing Math

For an $n$-qubit dense statevector requiring $b$ bytes per complex amplitude ($b = 16$ for `complex128`, $b = 8$ for `complex64`) within memory budget $M$ (75% of host RAM or safe active VRAM after Windows WDDM reserve):

$$n_{\max} = \left\lfloor \log_2\!\left(\frac{M}{b}\right) \right\rfloor$$

- **Classical simulators dominate** when non-Clifford circuits satisfy $n \le n_{\max}$, circuits are Clifford-dominated (polynomial stabilizer simulation), or entanglement is shallow (MPS/tensor-network tractable).
- **IBM Quantum QPU (Eagle / Heron / Nighthawk via Qiskit Runtime)** is justified for hardware noise/calibration studies, heavy-hex transpilation benchmarking, or high-entanglement non-Clifford circuits (~35–50+ qubits) exceeding exact classical memory ceilings — always auditing 2-qubit depth, little-endian qubit ordering, and error-mitigation shot multipliers (TREX/ZNE/PEC) before spending QPU-seconds.
