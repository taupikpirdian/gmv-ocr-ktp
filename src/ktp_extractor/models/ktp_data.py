"""Typed identity fields; field selection is enforced at serialization."""
from dataclasses import dataclass, fields
from datetime import date


@dataclass
class KTPData:
    nik: str | None = None
    no_sim: str | None = None
    nama_lengkap: str | None = None
    tempat_lahir: str | None = None
    tanggal_lahir: date | str | None = None
    jenis_kelamin: str | None = None
    golongan_darah: str | None = None
    alamat: str | None = None
    rt: str | None = None
    rw: str | None = None
    kelurahan_desa: str | None = None
    kecamatan: str | None = None
    kabupaten_kota: str | None = None
    provinsi: str | None = None
    agama: str | None = None
    status_perkawinan: str | None = None
    pekerjaan: str | None = None
    kewarganegaraan: str | None = None
    berlaku_hingga: str | None = None

    tempat_penerbitan: str | None = None
    tanggal_penerbitan: date | str | None = None

    def to_dict(self, enabled_fields: tuple[str, ...]) -> dict:
        return {name: (value.isoformat() if isinstance(value, date) else value)
                for name in enabled_fields for value in [getattr(self, name)]}


ALL_FIELDS = tuple(f.name for f in fields(KTPData))
DEFAULT_FIELDS = tuple(name for name in ALL_FIELDS if name not in
                       {"no_sim", "golongan_darah", "agama", "status_perkawinan", "berlaku_hingga", "tempat_penerbitan", "tanggal_penerbitan"})


def document_priority_fields(fields: tuple[str, ...], document_type: str) -> tuple[str, ...]:
    """Apply each document's required identity fields."""
    if document_type == 'kartu_nama':
        return tuple(dict.fromkeys(('nama_lengkap', *(name for name in fields if name not in {'nik', 'no_sim'}))))
    if document_type in {'sim', 'sim_au_nsw', 'sim_au_vic'}:
        return tuple(dict.fromkeys(('no_sim', *(name for name in fields if name != 'nik'))))
    return fields
