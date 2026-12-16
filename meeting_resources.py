"""Windows commit budget checks for this large CPU model experiment."""
def available_commit_gib():
    import ctypes
    from ctypes import wintypes
    class Status(ctypes.Structure):
        _fields_=[('dwLength',wintypes.DWORD),('dwMemoryLoad',wintypes.DWORD)]+[(name,ctypes.c_ulonglong) for name in ['ullTotalPhys','ullAvailPhys','ullTotalPageFile','ullAvailPageFile','ullTotalVirtual','ullAvailVirtual','ullAvailExtendedVirtual']]
    status=Status();status.dwLength=ctypes.sizeof(Status)
    function=ctypes.WinDLL('kernel32',use_last_error=True).GlobalMemoryStatusEx
    function.argtypes=[ctypes.POINTER(Status)];function.restype=wintypes.BOOL
    if not function(ctypes.byref(status)):raise ctypes.WinError(ctypes.get_last_error())
    return status.ullAvailPageFile/2**30

def check_meeting_memory(minimum_commit=8.,minimum_physical=4.5):
    import psutil
    from gpu_backend import enabled
    if not enabled():
        from minutes_runtime import release_before_memory_check
        release_before_memory_check()
    if enabled() and minimum_commit==8. and minimum_physical==4.5:minimum_commit,minimum_physical=4.,2.
    physical=psutil.virtual_memory().available/2**30
    commit=available_commit_gib()
    if physical<minimum_physical or commit<minimum_commit:
        raise RuntimeError(f'当前可用物理内存{physical:.2f}GiB、可用提交额度{commit:.2f}GiB。本轮建议至少{minimum_physical}GiB物理内存和{minimum_commit}GiB提交余量；请先关闭不用的软件再试。此检查不保证后续峰值一定足够。')
    return dict(available_physical_gib=physical,available_commit_gib=commit)
