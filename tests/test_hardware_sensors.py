import ctypes
import struct

import pytest

from ktp_extractor.utils.sensors import AppleSMC, HardwareSensors, decode_value


@pytest.mark.parametrize('kind,raw,expected', [
    (b'flt ',b'\x00\x00\x89\x42',68.5),
    (b'sp78',b'\x44\x80',68.5),
    (b'fpe2',b'\x2a\x7c',2719.),
    (b'ui8 ',b'\x02',2.),
    (b'flt ',b'\x00\x00\xc0\x7f',None),
    (b'flt ',b'\x00',None), (b'xxxx',b'\x00\x00',None),
])
def test_sensor_data_types(kind,raw,expected):
    assert decode_value(kind,raw)==expected


@pytest.mark.parametrize('fan_count,expected_fans', [(2.,[2719.,None]),(0.,[]),(None,None)])
def test_sensor_collection_reports_hottest_cpu_and_available_fans(monkeypatch,fan_count,expected_fans):
    from ktp_extractor.utils import sensors
    monkeypatch.setattr(sensors.platform,'system',lambda:'Darwin')
    monkeypatch.setattr(sensors.platform,'machine',lambda:'arm64')
    class Reader:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,key):
            return {'Tp01':62.5,'Tp02':68.5,'Tp04':float('nan'),'Tp05':999.,
                    'FNum':fan_count,'F0Ac':2719.}.get(key)
    sample=HardwareSensors(Reader).sample()
    assert sample=={'temperature_celsius':68.5,'fan_speeds_rpm':expected_fans}


def test_denied_sensor_access_is_optional(monkeypatch):
    from ktp_extractor.utils import sensors
    monkeypatch.setattr(sensors.platform,'system',lambda:'Darwin')
    def denied():raise OSError('access denied')
    assert HardwareSensors(denied).sample()=={'temperature_celsius':None,'fan_speeds_rpm':None}


def test_unsupported_os_does_not_open_native_frameworks(monkeypatch):
    from ktp_extractor.utils import sensors
    monkeypatch.setattr(sensors.platform,'system',lambda:'Linux')
    def unexpected():pytest.fail('native framework opened on unsupported OS')
    assert HardwareSensors(unexpected).sample()=={'temperature_celsius':None,'fan_speeds_rpm':None}


def test_smc_reads_key_information_then_sensor_bytes():
    class IOKit:
        def IOConnectCallStructMethod(self,connection,selector,source,length,target,size):
            data=source.raw
            assert selector==2 and length==80
            # This test boundary rejects any attempt to issue hardware writes.
            assert data[42] in {9,5}
            response=bytearray(80)
            if data[42]==9:
                struct.pack_into('=I',response,28,4)
                struct.pack_into('=I',response,32,int.from_bytes(b'flt ','big'))
            else:
                response[48:52]=b'\x00\x00\x89\x42'
            ctypes.memmove(target,bytes(response),80)
            return 0
    reader=AppleSMC();reader.io=IOKit();reader.connection=1
    assert reader.read('Tp01')==68.5
