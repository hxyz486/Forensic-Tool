"""Minimal Dokan 2 read-only adapter, isolated in the image worker on Windows x64."""
import ctypes as c
from ctypes import wintypes as w
import zlib


class Options(c.Structure):
    _fields_ = [
        ("Version", w.WORD), ("SingleThread", c.c_ubyte), ("Options", w.DWORD),
        ("GlobalContext", c.c_uint64), ("MountPoint", w.LPCWSTR), ("UNCName", w.LPCWSTR),
        ("Timeout", w.DWORD), ("AllocationUnitSize", w.DWORD), ("SectorSize", w.DWORD),
        ("VolumeSecurityDescriptorLength", w.DWORD), ("VolumeSecurityDescriptor", c.c_char * 16384),
    ]


class CallbackInfo(c.Structure):
    # Only the prefix through IsDirectory is accessed.
    _fields_ = [
        ("Context", c.c_uint64), ("DokanContext", c.c_uint64), ("Options", c.c_void_p),
        ("ProcessingContext", c.c_void_p), ("ProcessId", w.DWORD), ("IsDirectory", c.c_ubyte),
    ]


class FileInfo(c.Structure):
    _fields_ = [
        ("dwFileAttributes", w.DWORD), ("ftCreationTime", w.FILETIME), ("ftLastAccessTime", w.FILETIME),
        ("ftLastWriteTime", w.FILETIME), ("dwVolumeSerialNumber", w.DWORD), ("nFileSizeHigh", w.DWORD),
        ("nFileSizeLow", w.DWORD), ("nNumberOfLinks", w.DWORD),
        ("nFileIndexHigh", w.DWORD), ("nFileIndexLow", w.DWORD),
    ]


_NAMES = ("ZwCreateFile Cleanup CloseFile ReadFile WriteFile FlushFileBuffers GetFileInformation "
          "FindFiles FindFilesWithPattern SetFileAttributes SetFileTime DeleteFile DeleteDirectory "
          "MoveFile SetEndOfFile SetAllocationSize LockFile UnlockFile GetDiskFreeSpace GetVolumeInformation "
          "Mounted Unmounted GetFileSecurity SetFileSecurity FindStreams").split()


class Operations(c.Structure):
    _fields_ = [(name, c.c_void_p) for name in _NAMES]


def _attributes(out, node):
    out.dwFileAttributes = 0x10 if node.directory else 0x21  # directory or archive + read only
    out.nFileSizeHigh, out.nFileSizeLow = divmod(0 if node.directory else node.size, 1 << 32)
    ticks = max(0, int((node.modified + 11644473600) * 10000000))
    out.ftCreationTime = out.ftLastAccessTime = out.ftLastWriteTime = w.FILETIME(ticks & 0xffffffff, ticks >> 32)


def _write_string(buffer, length, value):
    if buffer and length:
        data = c.create_unicode_buffer(value[:length - 1])
        c.memmove(buffer, data, c.sizeof(data))


class Drive:
    def __init__(self, reader, letter):
        # Restrict DLL resolution to Windows System32, never the image directory.
        self.lib = lib = c.WinDLL("dokan2.dll", winmode=0x800)
        lib.DokanInit.restype = lib.DokanShutdown.restype = None
        lib.DokanCreateFileSystem.argtypes = (c.POINTER(Options), c.POINTER(Operations), c.POINTER(c.c_void_p))
        lib.DokanCloseHandle.argtypes = (c.c_void_p,)
        lib.DokanCloseHandle.restype = None
        lib.DokanIsFileSystemRunning.argtypes = (c.c_void_p,)
        self.handle = c.c_void_p()
        self.ops = Operations()
        self.callbacks = []
        self.options = Options(Version=200, SingleThread=0, Options=0x08 | 0x80,
                               MountPoint=letter + "\\", Timeout=30000)
        self._bind(reader)
        lib.DokanInit()
        result = lib.DokanCreateFileSystem(c.byref(self.options), c.byref(self.ops), c.byref(self.handle))
        if result:
            lib.DokanShutdown()
            raise OSError(f"Dokan 2 挂载失败（{result}），请检查驱动和盘符，或改用内置浏览。")

    def active(self):
        return bool(self.handle and self.lib.DokanIsFileSystemRunning(self.handle))

    def close(self):
        if self.handle:
            self.lib.DokanCloseHandle(self.handle)
            self.lib.DokanShutdown()
            self.handle = None

    def _bind(self, reader):
        path = w.LPCWSTR
        ptr, dword = c.c_void_p, w.DWORD
        info = c.POINTER(CallbackInfo)
        fill_data = c.WINFUNCTYPE(c.c_int, c.POINTER(w.WIN32_FIND_DATAW), info)

        def callback(name, *args, void=False):
            def bind(fn):
                def checked(*values):
                    try:
                        return fn(*values)
                    except (FileNotFoundError, NotADirectoryError, ValueError):
                        return 0xC0000034  # STATUS_OBJECT_NAME_NOT_FOUND
                    except Exception:
                        return 0xC0000185  # STATUS_IO_DEVICE_ERROR
                cb = c.WINFUNCTYPE(None if void else c.c_long, *args, info)(checked)
                self.callbacks.append(cb)
                setattr(self.ops, name, c.cast(cb, ptr))
                return fn
            return bind

        @callback("ZwCreateFile", path, ptr, dword, dword, dword, dword, dword)
        def open_file(name, security, access, attributes, share, disposition, options, context):
            if disposition not in (1, 3) or access & 0x40010116 or options & 0x1000:
                return 0xC00000A2  # STATUS_MEDIA_WRITE_PROTECTED
            node = reader.get(name)
            if options & 1 and not node.directory:
                return 0xC0000103  # STATUS_NOT_A_DIRECTORY
            if options & 0x40 and node.directory:
                return 0xC00000BA  # STATUS_FILE_IS_A_DIRECTORY
            context.contents.IsDirectory = int(node.directory)
            return 0

        @callback("Cleanup", path, void=True)
        @callback("CloseFile", path, void=True)
        def release(name, context):
            pass

        @callback("GetFileInformation", path, c.POINTER(FileInfo))
        def stat_file(name, dest, context):
            out = dest.contents
            _attributes(out, reader.get(name))
            out.nNumberOfLinks = 1
            out.dwVolumeSerialNumber = 0x485859
            out.nFileIndexLow = zlib.crc32(name.encode("utf8")) or 1
            return 0

        @callback("ReadFile", path, ptr, dword, w.LPDWORD, c.c_int64)
        def read_file(name, dest, length, count, offset, context):
            count[0] = 0
            data = reader.read(name, offset, length)
            if len(data) > length:
                return 0xC000000D
            c.memmove(dest, data, len(data))
            count[0] = len(data)
            return 0

        @callback("FindFiles", path, fill_data)
        def list_files(name, fill, context):
            for node in reader.children(name):
                if len(node.name.encode("utf-16-le")) > 510:
                    continue
                data = w.WIN32_FIND_DATAW()
                data.cFileName = node.name
                _attributes(data, node)
                if fill(c.byref(data), context):
                    break
            return 0

        @callback("GetVolumeInformation", ptr, dword, w.LPDWORD, w.LPDWORD, w.LPDWORD, ptr, dword)
        def volume(label, size, serial, limit, flags, fsname, fslen, context):
            _write_string(label, size, "HXY Image")
            _write_string(fsname, fslen, "Dokan")
            serial[0], limit[0], flags[0] = 0x485859, 255, 0x80000 | 0x2 | 0x4
            return 0

        @callback("GetDiskFreeSpace", *(c.POINTER(c.c_uint64),) * 3)
        def disk_space(available, total, free, context):
            available[0] = free[0] = 0
            total[0] = reader.size
            return 0

        @callback("Mounted", path)
        @callback("Unmounted")
        def notify(*args):
            return 0
