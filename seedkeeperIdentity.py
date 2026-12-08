"""Identity secrets (Seedkeeper type 0xC3, subtype 0x00).

Encoder/decoder from the reference implementation (seedkeeper_identity.py, spec
"SeedKeeper Identity Object Format"): must stay byte-compatible with it.

Label header : LV[label] LV[email] LV[given-name] LV[family-name] LV[flags]   (127 bytes max)
Secret data  : 13 LV fields, ordered by frequency, trailing empty fields omitted:
    tel | address-line1 | postal-code | city | country | bday+language | address-line2 |
    additional-name | organization | organization-title | region | url | tel-extension

LV = 1-byte length then the bytes. Text is UTF-8 (NFC, no control characters), digits are
packed BCD with an F filler nibble, country & language are 2 ASCII letters.

Below the reference code are helpers for the UI: header-only decoding (to list identities
without exporting them), display helpers and validation of user input (build_identity).
"""
from __future__ import annotations

import calendar
import datetime
import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, List, Optional

SECRET_TYPE_IDENTITY = 0xC3
SUBTYPE_DEFAULT = 0x00
LABEL_MAX = 127

# --- enumerations -----------------------------------------------------------
SEX = {"": 0, "M": 1, "F": 2, "X": 3}
HONORIFIC = {"": 0, "Mr": 1, "Mrs": 2, "Ms": 3, "Miss": 4, "Mx": 5, "Dr": 6, "Prof": 7}
FLAG_FAMILY_FIRST = 0x20
FLAG_NO_SPACE = 0x40


# --- primitives --------------------------------------------------------------
def encode_digits(s: str) -> bytes:
    if s and not (s.isascii() and s.isdigit()):
        raise ValueError("digits only")
    if len(s) % 2:
        s += "f"
    return bytes.fromhex(s)


def decode_digits(b: bytes) -> str:
    h = bytes(b).hex()
    if h.endswith("f"):
        h = h[:-1]
    if not h.isdigit() and h:
        raise ValueError("invalid BCD")
    return h


def utf8(s: str) -> bytes:
    s = unicodedata.normalize("NFC", s)
    if any(unicodedata.category(c) == "Cc" for c in s):
        raise ValueError("control characters not allowed")
    return s.encode("utf-8")


def lv_join(values: List[bytes]) -> bytes:
    while values and not values[-1]:          # omit trailing empty fields
        values = values[:-1]
    out = bytearray()
    for v in values:
        if len(v) > 255:
            raise ValueError("field longer than 255 bytes")
        out.append(len(v))
        out += v
    return bytes(out)


def lv_split(data: bytes) -> List[bytes]:
    out, i = [], 0
    data = bytes(data)
    while i < len(data):
        n = data[i]
        if i + 1 + n > len(data):
            raise ValueError("truncated field")
        out.append(data[i + 1:i + 1 + n])
        i += 1 + n
    return out


def a2(s: str, upper: bool) -> bytes:
    if not s:
        return b""
    s = s.upper() if upper else s.lower()
    if not re.fullmatch(r"[A-Za-z]{2}", s):
        raise ValueError("2 ASCII letters expected")
    return s.encode("ascii")


# --- data model -------------------------------------------------------------
@dataclass
class Identity:
    # header
    label: str = ""
    email: str = ""
    given_name: str = ""
    family_name: str = ""
    # secret, in storage order
    tel_country_code: str = ""   # digits, e.g. "32"
    tel_national: str = ""       # national significant number, no trunk prefix
    address_line1: str = ""
    postal_code: str = ""
    city: str = ""               # address-level2
    country: str = ""            # ISO 3166-1 alpha-2
    sex: str = ""                # "", M, F, X
    honorific_prefix: str = ""   # key of HONORIFIC
    family_first: bool = False
    no_space: bool = False
    bday_year: int = 0           # 0 = unknown
    bday_month: int = 0
    bday_day: int = 0
    language: str = ""           # ISO 639-1
    address_line2: str = ""
    additional_name: str = ""
    organization: str = ""
    organization_title: str = ""
    region: str = ""             # address-level1
    url: str = ""
    tel_extension: str = ""


def _tel(cc: str, national: str) -> bytes:
    if not cc and not national:
        return b""
    if not (1 <= len(cc) <= 3) or len(cc) + len(national) > 15:
        raise ValueError("country code 1-3 digits, total <= 15 digits (E.164)")
    return encode_digits(str(len(cc)) + cc + national)


def _flags(i: Identity) -> bytes:
    flags = SEX[i.sex] | (HONORIFIC[i.honorific_prefix] << 2)
    flags |= FLAG_FAMILY_FIRST if i.family_first else 0
    flags |= FLAG_NO_SPACE if i.no_space else 0
    return bytes([flags]) if flags else b""


def _bday_lang(i: Identity) -> bytes:
    bday = b""
    if i.bday_year or i.bday_month or i.bday_day:
        if not (0 <= i.bday_year <= 9999 and 0 <= i.bday_month <= 12 and 0 <= i.bday_day <= 31):
            raise ValueError("invalid birthday")
        bday = encode_digits(f"{i.bday_year:04d}{i.bday_month:02d}{i.bday_day:02d}")
    lang = a2(i.language, upper=False)
    if lang and not bday:
        bday = b"\x00\x00\x00\x00"
    return bday + lang


def encode_header(i: Identity) -> bytes:
    if not i.label:
        raise ValueError("profile label is required")
    h = lv_join([utf8(i.label), utf8(i.email), utf8(i.given_name),
                 utf8(i.family_name), _flags(i)])
    if len(h) > LABEL_MAX:
        raise ValueError(f"label header is {len(h)} bytes, max {LABEL_MAX}")
    return h


def encode_secret(i: Identity) -> bytes:
    return lv_join([
        _tel(i.tel_country_code, i.tel_national),
        utf8(i.address_line1),
        utf8(i.postal_code),
        utf8(i.city),
        a2(i.country, upper=True),
        _bday_lang(i),
        utf8(i.address_line2),
        utf8(i.additional_name),
        utf8(i.organization),
        utf8(i.organization_title),
        utf8(i.region),
        utf8(i.url),
        encode_digits(i.tel_extension),
    ])


def decode_header(header: bytes, i: Optional[Identity] = None) -> Identity:
    """Decode the label header only (available without exporting the secret)."""
    i = i if i is not None else Identity()
    h = lv_split(header)[:5] + [b""] * 5        # ignore unknown trailing fields
    i.label, i.email, i.given_name, i.family_name = (x.decode("utf-8") for x in h[:4])
    if h[4]:
        flags = h[4][0]
        i.sex = {v: k for k, v in SEX.items()}[flags & 0x03]
        i.honorific_prefix = {v: k for k, v in HONORIFIC.items()}[(flags >> 2) & 0x07]
        i.family_first = bool(flags & FLAG_FAMILY_FIRST)
        i.no_space = bool(flags & FLAG_NO_SPACE)
    return i


def decode_secret(secret: bytes, i: Optional[Identity] = None) -> Identity:
    """Decode the secret data (into i, e.g. an Identity with the header fields already decoded)."""
    i = i if i is not None else Identity()
    f = lv_split(secret)[:13] + [b""] * 13      # ignore unknown trailing fields

    def s(k):
        return f[k].decode("utf-8")

    if f[0]:
        d = decode_digits(f[0])
        n = int(d[0])
        i.tel_country_code, i.tel_national = d[1:1 + n], d[1 + n:]
    i.address_line1, i.postal_code, i.city = s(1), s(2), s(3)
    i.country = f[4].decode("ascii")
    p = f[5]
    if len(p) >= 4:
        d = decode_digits(p[0:4])
        i.bday_year, i.bday_month, i.bday_day = int(d[:4]), int(d[4:6]), int(d[6:8])
    if len(p) >= 6:
        i.language = p[4:6].decode("ascii")
    i.address_line2, i.additional_name = s(6), s(7)
    i.organization, i.organization_title = s(8), s(9)
    i.region, i.url = s(10), s(11)
    i.tel_extension = decode_digits(f[12])
    return i


def decode(header: bytes, secret: bytes) -> Identity:
    return decode_secret(secret, decode_header(header))


# --- derivation to autocomplete attributes ---------------------------------
def autocomplete(i: Identity) -> Dict[str, str]:
    sep = "" if i.no_space else " "
    parts = [i.family_name, i.given_name, i.additional_name] if i.family_first \
        else [i.given_name, i.additional_name, i.family_name]
    a = {
        "name": sep.join(p for p in parts if p),
        "honorific-prefix": i.honorific_prefix,
        "given-name": i.given_name,
        "additional-name": i.additional_name,
        "family-name": i.family_name,
        "email": i.email,
        "tel": f"+{i.tel_country_code}{i.tel_national}" if i.tel_country_code else "",
        "tel-country-code": f"+{i.tel_country_code}" if i.tel_country_code else "",
        "tel-national": i.tel_national,
        "tel-extension": i.tel_extension,
        "url": i.url,
        "street-address": "\n".join(x for x in (i.address_line1, i.address_line2) if x),
        "address-line1": i.address_line1,
        "address-line2": i.address_line2,
        "address-level1": i.region,
        "address-level2": i.city,
        "postal-code": i.postal_code,
        "country": i.country,
        "country-name": i.country,  # map via CLDR in the page's language when filling
        "organization": i.organization,
        "organization-title": i.organization_title,
        "bday": (f"{i.bday_year:04d}-{i.bday_month:02d}-{i.bday_day:02d}"
                 if i.bday_year and i.bday_month and i.bday_day else ""),
        "bday-day": str(i.bday_day) if i.bday_day else "",
        "bday-month": str(i.bday_month) if i.bday_month else "",
        "bday-year": str(i.bday_year) if i.bday_year else "",
        "sex": i.sex,
        "language": i.language,
    }
    return a


# --- display helpers ---------------------------------------------------------
SEX_NAMES = {"": "", "M": "Male", "F": "Female", "X": "Other (X)"}
NAME_ORDERS = [  # (option shown to the user, family_first, no_space)
    ("Given name first", False, False),
    ("Family name first", True, False),
    ("Given name first, no space", False, True),
    ("Family name first, no space", True, True),
]


def full_name(i: Identity, with_additional: bool = True) -> str:
    """'name' attribute: names joined following the name order flags."""
    sep = "" if i.no_space else " "
    additional = i.additional_name if with_additional else ""
    parts = [i.family_name, i.given_name, additional] if i.family_first \
        else [i.given_name, additional, i.family_name]
    return sep.join(p for p in parts if p)


def name_order_option(i: Identity) -> str:
    for option, family_first, no_space in NAME_ORDERS:
        if (family_first, no_space) == (i.family_first, i.no_space):
            return option
    return NAME_ORDERS[0][0]


def list_title(i: Identity) -> str:
    """Label shown in the list of secrets: descriptor - name - email."""
    return " - ".join(p for p in (i.label, full_name(i, with_additional=False), i.email) if p) or "Identity"


def short_title(i: Identity) -> str:
    """Label of the details screen: descriptor, else name, else email."""
    return i.label or full_name(i, with_additional=False) or i.email


def header_from_secret_header(secret_header: dict) -> Optional[Identity]:
    """Decode the identity label of a secret header (from 'label_list'), None if malformed."""
    try:
        return decode_header(bytes(secret_header.get('label_list', [])))
    except (ValueError, TypeError, KeyError):  # UnicodeDecodeError is a ValueError
        return None


def format_phone(i: Identity) -> str:
    return f"+{i.tel_country_code} {i.tel_national}" if i.tel_country_code else i.tel_national


def phone_e164(i: Identity) -> str:
    return f"+{i.tel_country_code}{i.tel_national}" if i.tel_country_code else i.tel_national


def format_birthday(i: Identity) -> str:
    """e.g. '14 March 1985', '14 March', 'March 1985', '1985' (unknown parts left out)."""
    parts = []
    if i.bday_day:
        parts.append(str(i.bday_day))
    if 1 <= i.bday_month <= 12:
        parts.append(calendar.month_name[i.bday_month])
    if i.bday_year:
        parts.append(str(i.bday_year))
    return " ".join(parts)


# --- user input --------------------------------------------------------------
# countries where the leading 0 is part of the national significant number (no trunk prefix)
NO_TRUNK_PREFIX_COUNTRY_CODES = {"39", "378", "379"}  # Italy, San Marino, Vatican
MAX_PHONE_DIGITS = 15  # E.164
MAX_EXTENSION_DIGITS = 16  # 8 bytes of BCD


def _strip_phone(s: str) -> str:
    return re.sub(r"[\s.\-/()]", "", s or "")


def build_identity(values: Dict[str, str]) -> Identity:
    """Validate user input and return an Identity, raising ValueError with a user message.

    values: text of the form fields, with keys:
        label, email, honorific_prefix, given_name, additional_name, family_name, sex,
        name_order (option of NAME_ORDERS), tel_country_code, tel_national, tel_extension, url,
        address_line1, address_line2, postal_code, city, region, country,
        organization, organization_title, bday_day, bday_month, bday_year, language
    Empty strings mean 'not set'. Raises ValueError if the identity cannot be encoded.
    """
    v = {k: (val or "").strip() for k, val in values.items()}
    i = Identity()

    # text fields
    text_fields = {
        'label': "Label", 'email': "Email", 'given_name': "Given name", 'family_name': "Family name",
        'additional_name': "Additional name", 'address_line1': "Address line 1",
        'address_line2': "Address line 2", 'postal_code': "Postal code", 'city': "City",
        'region': "State/Province", 'organization': "Organization", 'organization_title': "Job title",
        'url': "Website",
    }
    for key, name in text_fields.items():
        text = v.get(key, "")
        try:
            encoded = utf8(text)
        except ValueError:
            raise ValueError(f"{name}: control characters are not allowed.")
        if len(encoded) > 255:
            raise ValueError(f"{name} is too long (max 255 bytes).")
        setattr(i, key, unicodedata.normalize("NFC", text))
    if not i.label:
        raise ValueError("The label field is mandatory.")
    if i.email and not re.fullmatch(r"[^@\s]+@[^@\s]+", i.email):
        raise ValueError("Invalid email address.")

    # enumerations
    honorific = v.get('honorific_prefix', "")
    if honorific not in HONORIFIC:
        raise ValueError(f"Invalid title: {honorific}")
    i.honorific_prefix = honorific
    sex = v.get('sex', "")
    if sex not in SEX:
        raise ValueError(f"Invalid sex: {sex}")
    i.sex = sex
    orders = {option: (family_first, no_space) for option, family_first, no_space in NAME_ORDERS}
    i.family_first, i.no_space = orders.get(v.get('name_order', ""), (False, False))

    # phone: country calling code (1-3 digits) + national significant number (no trunk prefix)
    cc = _strip_phone(v.get('tel_country_code', ""))
    cc = cc[1:] if cc.startswith("+") else cc[2:] if cc.startswith("00") else cc
    national = _strip_phone(v.get('tel_national', ""))
    if cc or national:
        if not (cc.isascii() and cc.isdigit() and 1 <= len(cc) <= 3 and cc[0] != "0"):
            raise ValueError("Phone: the country calling code must have 1 to 3 digits (e.g. +32).")
        if not (national.isascii() and national.isdigit()):
            raise ValueError("Phone: the number must contain digits only.")
        if cc not in NO_TRUNK_PREFIX_COUNTRY_CODES:
            national = national.lstrip("0")  # trunk prefix
        if not national:
            raise ValueError("Phone: the number is missing.")
        if len(cc) + len(national) > MAX_PHONE_DIGITS:
            raise ValueError(f"Phone: the number is too long (max {MAX_PHONE_DIGITS} digits "
                             f"with the country code).")
    i.tel_country_code, i.tel_national = cc, national
    extension = _strip_phone(v.get('tel_extension', ""))
    if extension:
        if not (extension.isascii() and extension.isdigit()) or len(extension) > MAX_EXTENSION_DIGITS:
            raise ValueError(f"Phone extension: 1 to {MAX_EXTENSION_DIGITS} digits expected.")
        if not national:
            raise ValueError("Phone extension: the phone number is missing.")
    i.tel_extension = extension

    # country & language: 2 letters
    country = v.get('country', "")
    if country and not re.fullmatch(r"[A-Za-z]{2}", country):
        raise ValueError("Country: 2-letter ISO code expected (e.g. BE).")
    i.country = country.upper()
    language = v.get('language', "")
    if language and not re.fullmatch(r"[A-Za-z]{2}", language):
        raise ValueError("Language: 2-letter ISO code expected (e.g. fr).")
    i.language = language.lower()

    # birthday: each part optional (0 = unknown)
    def to_int(key, name, max_digits):
        text = v.get(key, "")
        if not text:
            return 0
        if not (text.isascii() and text.isdigit() and len(text) <= max_digits):
            raise ValueError(f"Birthday: invalid {name}.")
        return int(text)
    i.bday_day = to_int('bday_day', "day", 2)
    i.bday_month = to_int('bday_month', "month", 2)
    i.bday_year = to_int('bday_year', "year", 4)
    if v.get('bday_year') and not 1 <= i.bday_year <= datetime.date.today().year:
        raise ValueError("Birthday: invalid year.")
    if not 0 <= i.bday_month <= 12:
        raise ValueError("Birthday: invalid month.")
    if i.bday_day:
        # max day of the month (leap year assumed if the year is unknown)
        max_day = 31
        if i.bday_month:
            max_day = calendar.monthrange(i.bday_year or 2000, i.bday_month)[1]
        if not 1 <= i.bday_day <= max_day:
            raise ValueError("Birthday: invalid day.")

    # header size
    try:
        encode_header(i)
    except ValueError:
        raise ValueError(f"Label, email, given name and family name are too long "
                         f"(max {LABEL_MAX} bytes in total): please shorten the label.")
    encode_secret(i)  # should not fail after the checks above
    return i
