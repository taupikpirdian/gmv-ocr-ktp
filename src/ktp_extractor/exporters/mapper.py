"""Fixed GMV schema. Null uncertain formats without mutating extraction evidence."""
from datetime import date, datetime
from pathlib import Path
import re
from ktp_extractor.parsers.normalizer import DATE_PATTERN

FIELD_MAPPING = {
    'nik': 'nik', 'nama_lengkap': 'name', 'tempat_lahir': 'birthplace', 'tanggal_lahir': 'birthdate',
    'jenis_kelamin': 'gender', 'golongan_darah': 'blood_type', 'alamat': 'address', 'rt': 'rt', 'rw': 'rw',
    'kelurahan_desa': 'village', 'kecamatan': 'district', 'kabupaten_kota': 'city', 'provinsi': 'province',
    'agama': 'religion', 'status_perkawinan': 'marital_status', 'pekerjaan': 'occupation',
    'kewarganegaraan': 'citizenship', 'berlaku_hingga': 'valid_until',
    'tempat_penerbitan': 'issued_in', 'tanggal_penerbitan': 'issued_at',
}
OUTPUT_FIELDS = ('source_file', 'document_type', 'status', 'nik', 'name', 'birthplace', 'birthdate', 'gender', 'blood_type',
    'address', 'rt', 'rw', 'village', 'district', 'city', 'province', 'religion', 'marital_status',
    'occupation', 'citizenship', 'nationality_code', 'valid_until', 'is_lifetime', 'issued_in', 'issued_at')
# Conservative local aliases; unsupported country spellings/codes remain null.
COUNTRIES = {'INDONESIA': 'ID', 'MALAYSIA': 'MY', 'SINGAPURA': 'SG', 'SINGAPORE': 'SG',
    'JEPANG': 'JP', 'JAPAN': 'JP', 'AUSTRALIA': 'AU', 'AMERIKA SERIKAT': 'US',
    'UNITED STATES': 'US', 'INGGRIS': 'GB', 'UNITED KINGDOM': 'GB', 'JERMAN': 'DE',
    'GERMANY': 'DE', 'PRANCIS': 'FR', 'FRANCE': 'FR', 'BELANDA': 'NL', 'NETHERLANDS': 'NL'}
COUNTRIES.update({code: code for code in tuple(COUNTRIES.values())})


def iso_date(value) -> str | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    if not isinstance(value, str):
        return None
    value = value.strip()
    try:
        if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
            return date.fromisoformat(value).isoformat()
        match = DATE_PATTERN.fullmatch(value)
        if match:
            day, month, year = map(int, match.groups())
            return date(year, month, day).isoformat()
    except ValueError:
        pass
    return None


def clean_string(value) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


class GMVOutputMapper:
    def map(self, payload: dict, source_file: str) -> tuple[dict, list[dict]]:
        result = dict.fromkeys(OUTPUT_FIELDS)
        result['source_file'] = Path(source_file).name
        result['document_type'] = {'ktp': 'KTP', 'sim': 'SIM'}.get(str(payload.get('document_type', '')).lower())
        data = payload.get('data', {})
        metadata = payload.get('field_results', {})
        warnings = payload.get('warnings', [])
        suppressed = [];eligible = set()
        for internal, output in FIELD_MAPPING.items():
            value = data.get(internal)
            state = metadata.get(internal, {}).get('status')
            conflicting = len({str(v) for v in payload.get('field_candidates', {}).get(internal, [])}) > 1
            uncertain = any(w.get('field') == internal and w.get('code') in {
                'AMBIGUOUS_NIK', 'AMBIGUOUS_DATE', 'MULTIPLE_FIELD_CANDIDATES', 'INVALID_DATE_FORMAT'} for w in warnings)
            if state in {'invalid', 'ambiguous'} or conflicting or uncertain:
                if value is not None or conflicting or uncertain:
                    suppressed.append({'field': internal, 'code': 'EXPORT_FIELD_SUPPRESSED'})
                continue
            eligible.add(internal)
            result[output] = clean_string(value)
        for internal, output in (('tanggal_lahir', 'birthdate'), ('tanggal_penerbitan', 'issued_at')):
            if internal in eligible and data.get(internal) is not None:
                # Date objects are accepted only when no invalid/ambiguous metadata suppressed them.
                if metadata.get(internal, {}).get('status') not in {'invalid', 'ambiguous'}:
                    result[output] = iso_date(data.get(internal))
            if data.get(internal) is not None and result[output] is None:
                suppressed.append({'field': internal, 'code': 'EXPORT_FIELD_SUPPRESSED'})
        if result['nik'] is not None and not re.fullmatch(r'[0-9]{16}', result['nik']):
            result['nik'] = None;suppressed.append({'field': 'nik', 'code': 'EXPORT_FIELD_SUPPRESSED'})
        result['gender'] = {'LAKI-LAKI': 'MALE', 'PRIA': 'MALE', 'PEREMPUAN': 'FEMALE', 'WANITA': 'FEMALE'}.get((result['gender'] or '').upper())
        result['blood_type'] = (result['blood_type'] or '').upper() or None
        if result['blood_type'] not in {'A', 'B', 'AB', 'O'}:result['blood_type'] = None
        for field in ('rt', 'rw'):
            if result[field] is not None and not re.fullmatch(r'[0-9]+', result[field]):result[field] = None
        citizenship = (result['citizenship'] or '').upper()
        if citizenship == 'WNI':
            result['citizenship'] = 'WNI';result['nationality_code'] = 'ID'
        elif citizenship == 'WNA' or re.match(r'^WNA(?:\s|[-:/,])', citizenship):
            result['citizenship'] = 'WNA'
            country = re.sub(r'^WNA[\s:/,\-]*', '', citizenship).strip()
            result['nationality_code'] = COUNTRIES.get(country)
        else:
            result['citizenship'] = None
        expiry = result['valid_until']
        if expiry and expiry.upper() == 'SEUMUR HIDUP':
            result['valid_until'] = None;result['is_lifetime'] = True
        elif expiry and iso_date(expiry):
            result['valid_until'] = iso_date(expiry);result['is_lifetime'] = False
        else:
            result['valid_until'] = None
            if expiry:suppressed.append({'field': 'berlaku_hingga', 'code': 'EXPORT_FIELD_SUPPRESSED'})
        raw_status = str(payload.get('validation_status', '')).upper()
        if suppressed or raw_status == 'NEEDS_REVIEW':
            result['status'] = 'NEEDS_REVIEW'
        elif raw_status == 'READY':
            result['status'] = 'READY'
        return result, suppressed


def validate_record(record: dict) -> None:
    """Lightweight schema check for every emitted object; errors never contain values."""
    if tuple(record) != OUTPUT_FIELDS:
        raise ValueError('INVALID_EXPORT_SCHEMA')
    for name,value in record.items():
        if name == 'is_lifetime':
            if value is not None and not isinstance(value,bool):raise ValueError('INVALID_EXPORT_SCHEMA')
        elif value is not None and (not isinstance(value,str) or value == ''):
            raise ValueError('INVALID_EXPORT_SCHEMA')
    source = record['source_file']
    if not source or Path(source).name != source:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['document_type'] not in {None, 'KTP', 'SIM'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['status'] not in {None, 'READY', 'NEEDS_REVIEW'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['nik'] is not None and not re.fullmatch(r'[0-9]{16}',record['nik']):raise ValueError('INVALID_EXPORT_SCHEMA')
    for key in ('birthdate','valid_until','issued_at'):
        if record[key] is not None and (iso_date(record[key]) != record[key]):raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['gender'] not in {None,'MALE','FEMALE'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['blood_type'] not in {None,'A','B','AB','O'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['citizenship'] not in {None,'WNI','WNA'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['nationality_code'] is not None and not re.fullmatch(r'[A-Z]{2}',record['nationality_code']):raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['is_lifetime'] is True and record['valid_until'] is not None:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['is_lifetime'] is False and record['valid_until'] is None:raise ValueError('INVALID_EXPORT_SCHEMA')
