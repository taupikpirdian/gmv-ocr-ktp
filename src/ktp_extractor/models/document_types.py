"""Supported document kinds and syntax checks for the shared NIK column."""
import re

DOCUMENT_LABELS = {'ktp': 'KTP', 'ktp_sg': 'LAINNYA', 'ktp_zh': 'LAINNYA', 'identity_hk': 'LAINNYA', 'sim': 'SIM', 'sim_au_nsw': 'SIM', 'sim_au_vic': 'SIM', 'e_kitap': 'e-KITAP', 'kitas': 'KITAS',
                   'paspor': 'PASPOR', 'npwp': 'NPWP', 'kartu_nama': 'KARTU NAMA'}
SHARED_NIK_TYPES = frozenset({'e_kitap', 'kitas', 'paspor', 'npwp', 'ktp_sg', 'ktp_zh', 'identity_hk'})


def valid_identifier(value, document_type='ktp'):
    if not isinstance(value, str):
        return False
    if document_type == 'ktp_sg':
        return re.fullmatch(r'[A-Z][0-9]{7}[A-Z]', value) is not None
    if document_type == 'ktp_zh':
        return re.fullmatch(r'[A-Z][12][0-9]{8}', value) is not None
    if document_type == 'identity_hk':
        return re.fullmatch(r'[A-Z]{1,2}[0-9]{6} *[(][0-9A][)]', value) is not None
    if document_type not in SHARED_NIK_TYPES:
        return re.fullmatch(r'[0-9]{16}', value) is not None
    # These are basic OCR syntax checks, not document authenticity checks.
    # Preserve letters, leading zeros and printed separators exactly.
    pattern = r'[0-9][0-9 .-]*[0-9]' if document_type == 'npwp' else r'[A-Za-z0-9][A-Za-z0-9 ./-]*[A-Za-z0-9]'
    return (4 <= len(value) <= 40 and re.fullmatch(pattern, value) is not None
            and any(char in '0123456789' for char in value))
