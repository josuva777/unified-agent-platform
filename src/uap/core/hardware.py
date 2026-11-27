"""Real-Time Hardware Governor — Safe Budget = Free RAM - 20% OS Buffer."""

from __future__ import annotations

import ctypes
import os
import platform
import subprocess
from dataclasses import dataclass, asdict
from typing import Dict, Any

try:
    import resource
except ImportError:
    resource = None  # type: ignore[assignment]


@dataclass
class HardwareSnapshot:
    os_name: str
    cpu_cores: int
    total_ram_mb: float
    available_ram_mb: float
    safe_budget_mb: float
    process_rss_mb: float
    manual_cap_mb: int
    effective_budget_mb: float
    tier: str
    recommended_max_parallel_agents: int
    recommended_sandbox_mode: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _read_memory_mb() -> tuple[float, float]:
    """Return (total_ram_mb, available_ram_mb) across Linux, macOS, and Windows."""
    system = platform.system().lower()
    if system == "linux" and os.path.exists("/proc/meminfo"):
        meminfo: Dict[str, int] = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split(":")
                if len(parts) == 2:
                    val = parts[1].strip().split()[0]
                    if val.isdigit():
                        meminfo[parts[0].strip()] = int(val)
        total_kb = meminfo.get("MemTotal", 0)
        avail_kb = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
        return round(total_kb / 1024.0, 1), round(avail_kb / 1024.0, 1)

    if system == "windows":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        return round(stat.ullTotalPhys / (1024 * 1024), 1), round(stat.ullAvailPhys / (1024 * 1024), 1)

    if system == "darwin":
        try:
            total_bytes = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"]).strip())
            total_mb = round(total_bytes / (1024 * 1024), 1)
            return total_mb, round(total_mb * 0.5, 1)
        except Exception:
            pass

    return 8192.0, 4096.0


def _read_process_rss_mb() -> float:
    """Return current process resident set size (RSS) in megabytes."""
    try:
        if os.path.exists("/proc/self/status"):
            with open("/proc/self/status", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("VmRSS:"):
                        kb = int(line.split()[1])
                        return round(kb / 1024.0, 2)
        if platform.system().lower() == "windows":
            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            kernel32 = ctypes.windll.kernel32
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            handle = kernel32.GetCurrentProcess()
            get_mem_info = getattr(kernel32, "K32GetProcessMemoryInfo", None)
            if get_mem_info is None:
                get_mem_info = ctypes.windll.psapi.GetProcessMemoryInfo
            get_mem_info.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
                ctypes.c_ulong,
            ]
            get_mem_info.restype = ctypes.c_int
            if get_mem_info(handle, ctypes.byref(counters), counters.cb):
                return round(counters.WorkingSetSize / (1024 * 1024), 2)
            return 0.0
        if resource is not None:
            usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            # Linux reports KB; macOS reports bytes
            if platform.system().lower() == "darwin":
                return round(usage / (1024 * 1024), 2)
            return round(usage / 1024.0, 2)
    except Exception:
        return 0.0
    return 0.0


class HardwareGovernor:
    """Computes safe real-time resource budgets with manual override support."""

    def __init__(self, manual_cap_mb: int = 0) -> None:
        self.manual_cap_mb = max(0, manual_cap_mb)

    def set_manual_cap(self, cap_mb: int) -> None:
        self.manual_cap_mb = max(0, cap_mb)

    def snapshot(self) -> HardwareSnapshot:
        total_mb, avail_mb = _read_memory_mb()
        os_safety_buffer = total_mb * 0.20
        safe_budget = round(max(128.0, avail_mb - os_safety_buffer), 1)
        effective_budget = (
            round(min(safe_budget, float(self.manual_cap_mb)), 1)
            if self.manual_cap_mb > 0
            else safe_budget
        )

        total_gb = total_mb / 1024.0
        if total_gb <= 10.0:
            tier = "budget_laptop_2_8gb"
            max_agents = 1
            sandbox_mode = "mmap_sqlite_single_worker"
        elif total_gb <= 28.0:
            tier = "everyday_pc_12_24gb"
            max_agents = 4
            sandbox_mode = "bounded_local_workers"
        elif total_gb <= 80.0:
            tier = "pro_workstation_32_64gb"
            max_agents = 8
            sandbox_mode = "warm_worker_pool"
        else:
            tier = "beast_mode_96gb_plus"
            max_agents = 16
            sandbox_mode = "in_memory_full_parallel"

        return HardwareSnapshot(
            os_name=f"{platform.system()} {platform.release()}",
            cpu_cores=os.cpu_count() or 1,
            total_ram_mb=total_mb,
            available_ram_mb=avail_mb,
            safe_budget_mb=safe_budget,
            process_rss_mb=_read_process_rss_mb(),
            manual_cap_mb=self.manual_cap_mb,
            effective_budget_mb=effective_budget,
            tier=tier,
            recommended_max_parallel_agents=max_agents,
            recommended_sandbox_mode=sandbox_mode,
        )
