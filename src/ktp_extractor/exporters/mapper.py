"""Fixed GMV schema. Null uncertain formats without mutating extraction evidence."""
from datetime import date, datetime
from pathlib import Path
import re
import unicodedata
from ktp_extractor.parsers.normalizer import DATE_PATTERN, valid_sim_number, valid_occupation
from ktp_extractor.models.validation_result import OPTIONAL_OUTPUT_FIELDS
from ktp_extractor.models.document_types import DOCUMENT_LABELS, SHARED_NIK_TYPES, valid_identifier
from ktp_extractor.models.ktp_data import document_priority_fields

FIELD_MAPPING = {
    'nik': 'nik', 'no_sim': 'no_sim', 'nama_lengkap': 'name', 'tempat_lahir': 'birthplace', 'tanggal_lahir': 'birthdate',
    'jenis_kelamin': 'gender', 'golongan_darah': 'blood_type', 'alamat': 'address', 'rt': 'rt', 'rw': 'rw',
    'kelurahan_desa': 'village', 'kecamatan': 'district', 'kabupaten_kota': 'city', 'provinsi': 'province',
    'agama': 'religion', 'status_perkawinan': 'marital_status', 'pekerjaan': 'occupation',
    'kewarganegaraan': 'citizenship', 'berlaku_hingga': 'valid_until',
    'tempat_penerbitan': 'issued_in', 'tanggal_penerbitan': 'issued_at',
}
OUTPUT_FIELDS = ('source_file', 'phone_number', 'document_type', 'status', 'nik', 'no_sim', 'name', 'birthplace', 'birthdate', 'gender', 'blood_type',
    'address', 'rt', 'rw', 'village', 'district', 'city', 'province', 'religion', 'marital_status',
    'occupation', 'citizenship', 'citizenship_source', 'nationality_code', 'valid_until', 'is_lifetime', 'issued_in', 'issued_at', 'type')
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
    if not isinstance(value, str):
        return None
    # Apply the same noise policy to every exported identity field, including
    # symbols inside values. Keep meaningful name/address/date punctuation.
    cleaned = ''.join(ch if (ch.isalnum() or ch.isspace()
        or unicodedata.category(ch).startswith('M') or ch in ".,'’-/()&:") else ' '
        for ch in value)
    # A colon is meaningful inside an address token (A:3), not as a separator.
    cleaned = re.sub(r'(?<!\w):|:(?!\w)', ' ', cleaned)
    cleaned = ' '.join(cleaned.split())
    cleaned = re.sub(r'^[^\w]+', '', cleaned).rstrip(" ,:-/(&'’")
    return cleaned or None


def phone_from_filename(source_file: str) -> str | None:
    """Keep one unambiguous Indonesian mobile number, never an ID or copy suffix."""
    candidates = set(re.findall(r'(?<![0-9])(?:08[0-9]{7,11}|\+?628[0-9]{7,11})(?![0-9])',
                                Path(source_file).stem))
    return next(iter(candidates)) if len(candidates) == 1 else None


class GMVOutputMapper:
    def map(self, payload: dict, source_file: str) -> tuple[dict, list[dict]]:
        result = dict.fromkeys(OUTPUT_FIELDS)
        result['source_file'] = Path(source_file).name
        result['phone_number'] = phone_from_filename(source_file)
        document_type = str(payload.get('document_type', '')).lower()
        result['document_type'] = DOCUMENT_LABELS.get(document_type)
        data = payload.get('data', {})
        metadata = payload.get('field_results', {})
        warnings = payload.get('warnings', [])
        citizenship_defaulted = payload.get('field_fallbacks',{}).get('kewarganegaraan') == {
            'value':'WNI','source':'USER_DEFAULT'}
        omissions=set(payload.get('field_omissions',[])) & set(OPTIONAL_OUTPUT_FIELDS)
        lifetime_defaulted = result['document_type'] == 'KTP' and payload.get('field_fallbacks',{}).get('berlaku_hingga') == {
            'value':'SEUMUR HIDUP','source':'USER_DEFAULT'}
        expiry_fallback=payload.get('field_fallbacks',{}).get('berlaku_hingga') or {}
        sim_default=iso_date(expiry_fallback.get('value')) if result['document_type'] == 'SIM' and expiry_fallback.get('source') == 'USER_DEFAULT' else None
        suppressed = [];eligible = set()
        for internal, output in FIELD_MAPPING.items():
            if document_type == 'kartu_nama' and internal in {'nik', 'no_sim'}:
                continue
            if internal in omissions:
                continue
            if internal == 'berlaku_hingga' and lifetime_defaulted:
                result[output]='SEUMUR HIDUP'
                continue
            if internal == 'berlaku_hingga' and sim_default is not None:
                result[output]=sim_default
                continue
            if internal == 'kewarganegaraan' and citizenship_defaulted:
                result[output] = 'WNI'
                continue
            value = data.get(internal)
            # Check original evidence before symbol cleanup, including old saved
            # results. Invalid optional occupations are blank, never repaired.
            if internal == 'pekerjaan' and not valid_occupation(value):
                continue
            state = metadata.get(internal, {}).get('status')
            conflicting = len({str(v) for v in payload.get('field_candidates', {}).get(internal, [])}) > 1
            uncertain = any(w.get('field') == internal and w.get('code') in {
                'AMBIGUOUS_NIK', 'AMBIGUOUS_DATE', 'MULTIPLE_FIELD_CANDIDATES', 'INVALID_DATE_FORMAT'} for w in warnings)
            if state in {'invalid', 'ambiguous'} or conflicting or uncertain:
                if value is not None or conflicting or uncertain:
                    suppressed.append({'field': internal, 'code': 'EXPORT_FIELD_SUPPRESSED'})
                continue
            eligible.add(internal)
            if internal == 'nik' and document_type in SHARED_NIK_TYPES:
                # Validate original evidence; cleanup must never repair an ID.
                if value is not None and not valid_identifier(value, document_type):
                    suppressed.append({'field': 'nik', 'code': 'EXPORT_FIELD_SUPPRESSED'})
                    continue
                result[output] = value
            else:
                result[output] = clean_string(value)
        for internal, output in (('tanggal_lahir', 'birthdate'), ('tanggal_penerbitan', 'issued_at')):
            if internal in omissions:
                continue
            if internal in eligible and data.get(internal) is not None:
                # Date objects are accepted only when no invalid/ambiguous metadata suppressed them.
                if metadata.get(internal, {}).get('status') not in {'invalid', 'ambiguous'}:
                    result[output] = iso_date(data.get(internal))
            if data.get(internal) is not None and result[output] is None:
                suppressed.append({'field': internal, 'code': 'EXPORT_FIELD_SUPPRESSED'})
        if result['nik'] is not None and not valid_identifier(result['nik'], document_type):
            result['nik'] = None;suppressed.append({'field': 'nik', 'code': 'EXPORT_FIELD_SUPPRESSED'})
        if result['no_sim'] is not None and not valid_sim_number(result['no_sim'], document_type):
            result['no_sim'] = None;suppressed.append({'field': 'no_sim', 'code': 'EXPORT_FIELD_SUPPRESSED'})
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
        if result['citizenship'] is not None:
            result['citizenship_source'] = 'USER_DEFAULT' if citizenship_defaulted else 'OCR'
        expiry = result['valid_until']
        if expiry and expiry.upper() == 'SEUMUR HIDUP':
            result['valid_until'] = None;result['is_lifetime'] = True
        elif expiry and iso_date(expiry):
            result['valid_until'] = iso_date(expiry);result['is_lifetime'] = False
        else:
            result['valid_until'] = None
            if expiry:suppressed.append({'field': 'berlaku_hingga', 'code': 'EXPORT_FIELD_SUPPRESSED'})
        raw_status = str(payload.get('validation_status', '')).upper()
        # Optional values may be blank without changing the document disposition.
        # Only suppression of the document's identity fields blocks READY.
        priority_fields = {'nama_lengkap', 'no_sim' if result['document_type'] == 'SIM' else 'nik'}
        priority_fields.update(payload.get('validation_policy', {}).get('priority_fields', []))
        if result['document_type'] == 'SIM':
            priority_fields.discard('nik')
        priority_fields = set(document_priority_fields(tuple(priority_fields), document_type))
        suppressed = [issue for issue in suppressed if issue['field'] in priority_fields]
        if result['document_type'] == 'SIM' and result['no_sim'] is None:
            suppressed.append({'field': 'no_sim', 'code': 'MISSING_PRIORITY_FIELD'})
        if suppressed or raw_status == 'NEEDS_REVIEW':
            result['status'] = 'NEEDS_REVIEW'
        elif raw_status == 'READY':
            result['status'] = 'READY'
        result['type'] = ('BUSINESS' if re.match(r'^(?:PT|CV)(?=$|[\s.])', result['name'] or '', re.I)
                          else 'INDIVIDUAL')
        return result, suppressed


def map_batch_result(result) -> tuple[dict, list[dict]]:
    """Use the same disposition for JSON and Excel, including terminal failures."""
    payload = result.structured or {}
    row, issues = GMVOutputMapper().map(payload, result.source_file)
    error = None
    if result.job_status == 'CANCELLED':
        row['status'] = 'CANCELLED';error = result.error_code or 'CANCELLED'
    elif result.validation_status == 'UNSUPPORTED' or payload.get('document_type') == 'non_ktp':
        row['status'] = 'UNSUPPORTED';error = 'UNSUPPORTED_DOCUMENT'
    elif result.job_status == 'FAILED' or result.validation_status == 'FAILED':
        row['status'] = 'FAILED';error = result.error_code or 'OCR_ERROR'
    elif payload.get('document_type') not in DOCUMENT_LABELS:
        row['status'] = 'FAILED';error = 'DOCUMENT_TYPE_UNKNOWN'
    else:
        row['status'] = 'NEEDS_REVIEW' if result.validation_status != 'READY' or issues else 'READY'
        validate_record(row)
    return {**row, 'error_code': error}, issues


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
    if record['document_type'] not in {None, *DOCUMENT_LABELS.values()}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['status'] not in {None, 'READY', 'NEEDS_REVIEW'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['type'] not in {'BUSINESS', 'INDIVIDUAL'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['phone_number'] is not None and not re.fullmatch(r'(?:08[0-9]{7,11}|\+?628[0-9]{7,11})', record['phone_number']):
        raise ValueError('INVALID_EXPORT_SCHEMA')
    document_type = next((kind for kind, label in DOCUMENT_LABELS.items() if label == record['document_type']), 'ktp')
    if record['nik'] is not None and not (valid_identifier(record['nik'], document_type) or
            record['document_type'] == 'LAINNYA' and any(valid_identifier(record['nik'], kind) for kind in ('ktp_sg', 'ktp_zh', 'identity_hk'))):raise ValueError('INVALID_EXPORT_SCHEMA')
    for key in ('birthdate','valid_until','issued_at'):
        if record[key] is not None and (iso_date(record[key]) != record[key]):raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['gender'] not in {None,'MALE','FEMALE'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['blood_type'] not in {None,'A','B','AB','O'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['citizenship'] not in {None,'WNI','WNA'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['citizenship_source'] not in {None,'OCR','USER_DEFAULT'}:raise ValueError('INVALID_EXPORT_SCHEMA')
    if (record['citizenship'] is None) != (record['citizenship_source'] is None):raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['citizenship_source'] == 'USER_DEFAULT' and (record['citizenship'] != 'WNI' or record['nationality_code'] != 'ID'):
        raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['nationality_code'] is not None and not re.fullmatch(r'[A-Z]{2}',record['nationality_code']):raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['is_lifetime'] is True and record['valid_until'] is not None:raise ValueError('INVALID_EXPORT_SCHEMA')
    if record['is_lifetime'] is False and record['valid_until'] is None:raise ValueError('INVALID_EXPORT_SCHEMA')
