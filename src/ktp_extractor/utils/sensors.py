"""Optional read-only AppleSMC telemetry. Never changes fan/thermal controls.

Uses the AppleSMC 80-byte key-data ABI through IOKit selector 2. Commands
9 (key information) and 5 (read bytes) are the only commands issued.
"""
import ctypes as ct
import math
import platform
import struct


def decode_value(kind: bytes, raw: bytes) -> float | None:
    if kind == b'flt ' and len(raw) == 4:
        value = struct.unpack('<f', raw)[0]
    elif kind == b'sp78' and len(raw) == 2:
        value = int.from_bytes(raw, 'big', signed=True)/256
    elif kind == b'fpe2' and len(raw) == 2:
        value = int.from_bytes(raw, 'big')/4
    elif kind == b'ui8 ' and len(raw) == 1:
        value = float(raw[0])
    else:
        return None
    return value if math.isfinite(value) else None


class AppleSMC:
    """A short-lived connection, closed after each resource sample."""
    def __enter__(self):
        self.io = ct.CDLL('/System/Library/Frameworks/IOKit.framework/IOKit')
        system = ct.CDLL('/usr/lib/libSystem.B.dylib')
        self.io.IOServiceMatching.argtypes = [ct.c_char_p]
        self.io.IOServiceMatching.restype = ct.c_void_p
        self.io.IOServiceGetMatchingService.argtypes = [ct.c_uint, ct.c_void_p]
        self.io.IOServiceGetMatchingService.restype = ct.c_uint
        self.io.IOServiceOpen.argtypes = [ct.c_uint, ct.c_uint, ct.c_uint, ct.POINTER(ct.c_uint)]
        self.io.IOServiceOpen.restype = ct.c_int
        self.io.IOObjectRelease.argtypes = [ct.c_uint]
        self.io.IOServiceClose.argtypes = [ct.c_uint]
        self.io.IOConnectCallStructMethod.argtypes = [ct.c_uint, ct.c_uint, ct.c_void_p,
            ct.c_size_t, ct.c_void_p, ct.POINTER(ct.c_size_t)]
        self.io.IOConnectCallStructMethod.restype = ct.c_int
        service = self.io.IOServiceGetMatchingService(0, self.io.IOServiceMatching(b'AppleSMC'))
        if not service:
            raise OSError('SMC_UNAVAILABLE')
        self.connection = ct.c_uint()
        try:
            task = ct.c_uint.in_dll(system, 'mach_task_self_').value
            status = self.io.IOServiceOpen(service, task, 0, ct.byref(self.connection))
        finally:
            self.io.IOObjectRelease(service)
        if status:
            raise OSError('SMC_ACCESS_UNAVAILABLE')
        return self

    def __exit__(self, *args):
        self.io.IOServiceClose(self.connection)

    def _call(self, data: bytearray) -> bytes | None:
        source = ct.create_string_buffer(bytes(data), 80)
        target = ct.create_string_buffer(80)
        size = ct.c_size_t(80)
        status = self.io.IOConnectCallStructMethod(self.connection, 2, source, 80, target, ct.byref(size))
        if status or size.value != 80 or target.raw[40]:
            return None
        return target.raw

    def read(self, key: str) -> float | None:
        encoded = key.encode('ascii')
        if len(encoded) != 4:
            return None
        data = bytearray(80)
        struct.pack_into('=I', data, 0, int.from_bytes(encoded, 'big'))
        data[42] = 9
        info = self._call(data)
        if info is None:
            return None
        length = struct.unpack_from('=I', info, 28)[0]
        kind = struct.unpack_from('=I', info, 32)[0].to_bytes(4, 'big')
        if not 0 < length <= 32:
            return None
        data[28:40] = info[28:40]
        data[42] = 5
        result = self._call(data)
        return decode_value(kind, result[48:48+length]) if result is not None else None


class HardwareSensors:
    def __init__(self, reader_factory=AppleSMC):
        self.reader_factory = reader_factory

    def sample(self) -> dict:
        result = {'temperature_celsius': None, 'fan_speeds_rpm': None}
        if platform.system() != 'Darwin':
            return result
        try:
            with self.reader_factory() as reader:
                keys = ([f'Tp{index:02d}' for index in range(1, 17)]
                        if platform.machine() == 'arm64' else ['TC0P'])
                temperatures = [reader.read(key) for key in keys]
                valid = [v for v in temperatures if v is not None and math.isfinite(v) and 0 < v < 150]
                if valid:
                    result['temperature_celsius'] = max(valid)
                count = reader.read('FNum')
                if count is not None and math.isfinite(count) and count.is_integer() and 0 <= count <= 8:
                    speeds = [reader.read(f'F{index}Ac') for index in range(int(count))]
                    result['fan_speeds_rpm'] = [v if v is not None and math.isfinite(v) and 0 <= v <= 50000
                                              else None for v in speeds]
        except (OSError, AttributeError, ValueError, TypeError, struct.error):
            # Missing hardware, denied access, and unsupported sensor types are
            # optional telemetry failures; never interrupt document processing.
            pass
        return result
