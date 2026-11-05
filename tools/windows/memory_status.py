"""Read Windows commit pressure and the owned frontend's memory without spawning tools."""
import ctypes
from ctypes import wintypes


class PerformanceInfo(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD)] + [(name, ctypes.c_size_t) for name in (
        'CommitTotal', 'CommitLimit', 'CommitPeak', 'PhysicalTotal', 'PhysicalAvailable',
        'SystemCache', 'KernelTotal', 'KernelPaged', 'KernelNonpaged', 'PageSize')] + [
        (name, wintypes.DWORD) for name in ('HandleCount', 'ProcessCount', 'ThreadCount')]


class ProcessMemory(ctypes.Structure):
    _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize',
        'QuotaPeakPagedPoolUsage', 'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
        'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage', 'PrivateUsage')]


def collect_memory(frontend_pid=None):
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    psapi.GetPerformanceInfo.argtypes = [ctypes.POINTER(PerformanceInfo), wintypes.DWORD]
    psapi.GetPerformanceInfo.restype = wintypes.BOOL
    info = PerformanceInfo(); info.cb = ctypes.sizeof(info)
    if not psapi.GetPerformanceInfo(ctypes.byref(info), info.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    page = info.PageSize
    result = {'ok': True, 'physicalTotalBytes': info.PhysicalTotal * page,
              'physicalAvailableBytes': info.PhysicalAvailable * page,
              'commitTotalBytes': info.CommitTotal * page, 'commitLimitBytes': info.CommitLimit * page,
              'commitAvailableBytes': max(0, info.CommitLimit - info.CommitTotal) * page}
    if frontend_pid:
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000 | 0x0010, False, frontend_pid)
        if handle:
            try:
                psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD]
                psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
                memory = ProcessMemory(); memory.cb = ctypes.sizeof(memory)
                if psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.cb):
                    result['frontend'] = {'pid': frontend_pid, 'privateBytes': memory.PrivateUsage,
                                          'workingSetBytes': memory.WorkingSetSize}
            finally:
                kernel.CloseHandle(handle)
    return result


def memory_issues(snapshot):
    if snapshot.get('ok') is not True: return []
    issues = []
    if (snapshot['commitAvailableBytes'] < 1024**3
            or snapshot['physicalAvailableBytes'] < 256 * 1024**2):
        issues.append({'code': 'HOST_MEMORY_PRESSURE'})
    if snapshot.get('frontend', {}).get('privateBytes', 0) > 768 * 1024**2:
        issues.append({'code': 'FRONTEND_MEMORY_HIGH'})
    return issues
