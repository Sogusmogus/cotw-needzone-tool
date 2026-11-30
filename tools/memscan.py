"""Read and search the memory of a running process (Windows, ctypes only). Strictly read-only."""
import ctypes
import ctypes.wintypes as wt
import struct

from texts import T

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
MEM_COMMIT = 0x1000
PAGE_GUARD = 0x100
PAGE_NOACCESS = 0x01
READABLE = {0x02, 0x04, 0x08, 0x20, 0x40, 0x80}   # R, RW, WC, XR, XRW, XWC
WRITABLE = {0x04, 0x08, 0x40, 0x80}   # data pages
TH32CS_SNAPPROCESS = 0x2

k32 = ctypes.WinDLL('kernel32', use_last_error=True)


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('PartitionId', wt.WORD),
                ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD)]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD), ('th32ProcessID', wt.DWORD),
                ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wt.DWORD), ('cntThreads', wt.DWORD),
                ('th32ParentProcessID', wt.DWORD), ('pcPriClassBase', ctypes.c_long), ('dwFlags', wt.DWORD),
                ('szExeFile', ctypes.c_wchar * 260)]


k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                                  ctypes.POINTER(ctypes.c_size_t)]
k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MEMORY_BASIC_INFORMATION), ctypes.c_size_t]
k32.VirtualQueryEx.restype = ctypes.c_size_t
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Process32NextW.argtypes = k32.Process32FirstW.argtypes
k32.CloseHandle.argtypes = [wt.HANDLE]


def find_pid(exe_name):
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    e = PROCESSENTRY32W()
    e.dwSize = ctypes.sizeof(e)
    try:
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == exe_name.lower():
                return e.th32ProcessID
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return None


class Process:
    def __init__(self, exe_name='theHunterCotW_F.exe'):
        self.pid = find_pid(exe_name)
        if not self.pid:
            raise RuntimeError(T('err_not_running', exe=exe_name))
        self.h = k32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, self.pid)
        if not self.h:
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self):
        k32.CloseHandle(self.h)

    def regions(self, writable_only=True):
        addr = 0
        mbi = MEMORY_BASIC_INFORMATION()
        while k32.VirtualQueryEx(self.h, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            base, size = mbi.BaseAddress or 0, mbi.RegionSize
            prot = mbi.Protect & 0xFF
            if (mbi.State == MEM_COMMIT and not (mbi.Protect & PAGE_GUARD)
                    and prot in (WRITABLE if writable_only else READABLE)):
                yield base, size
            addr = base + size
            if addr >= 0x7FFFFFFFFFFF:
                break

    def read(self, addr, size):
        buf = ctypes.create_string_buffer(size)
        n = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, size, ctypes.byref(n)):
            return None
        return buf.raw[:n.value]

    def u32(self, a):
        b = self.read(a, 4)
        return struct.unpack('<I', b)[0] if b else None

    def u64(self, a):
        b = self.read(a, 8)
        return struct.unpack('<Q', b)[0] if b else None

    def snapshot(self, writable_only=True, chunk=64 << 20):
        """Yields (base address, bytes) for all readable regions (large regions in chunks)."""
        for base, size in self.regions(writable_only):
            off = 0
            while off < size:
                n = min(chunk, size - off)
                data = self.read(base + off, n)
                if data:
                    yield base + off, data
                off += n

    def find_all(self, needles, writable_only=True):
        """needles: dict name -> bytes. Returns dict name -> [addresses]."""
        hits = {k: [] for k in needles}
        for base, data in self.snapshot(writable_only):
            for k, nb in needles.items():
                i = data.find(nb)
                while i >= 0:
                    hits[k].append(base + i)
                    i = data.find(nb, i + 1)
        return hits
