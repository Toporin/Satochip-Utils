"""Credit card secrets (Seedkeeper type 0xC2, subtype 0x00).

Pure functions, must stay byte-compatible with Seedkeeper-Agent's credit_card.py.

Both the header label and the secret data are a list of size-prefixed fields,
[size(1b) | bytes]; trailing empty fields may be left out.

Header label (127 bytes at most), readable without exporting the secret:
    descriptor | name | first_digits | last_digits
Secret data:
    number | exp (MMYY) | csc | given_name | additional_name | family_name

Text fields are UTF-8. Digit fields (first_digits, last_digits, number, exp, csc)
are packed BCD, two digits per byte, with an F nibble after an odd number of digits:
"123" -> 12 3F.
"""

from typing import Dict, List, Optional, Tuple

CREDIT_CARD_SUBTYPE = 0x00
MAX_LABEL_BYTES = 127

# user input limits
MIN_NUMBER_DIGITS = 8
MAX_NUMBER_DIGITS = 20
NB_MASK_DIGITS = 4  # number of first & last digits stored in the label
MIN_CSC_DIGITS = 3
MAX_CSC_DIGITS = 4

LABEL_FIELDS = ("descriptor", "name", "first_digits", "last_digits")
LABEL_DIGIT_FIELDS = ("first_digits", "last_digits")
SECRET_FIELDS = ("number", "exp", "csc", "given_name", "additional_name", "family_name")
SECRET_DIGIT_FIELDS = ("number", "exp", "csc")


class CreditCardFormatError(ValueError):
    pass


def encode_digits(digits: str) -> bytes:
    if digits and not (digits.isascii() and digits.isdigit()):
        raise CreditCardFormatError("digits only")
    if len(digits) % 2:
        digits += "f"
    return bytes.fromhex(digits)


def decode_digits(raw: bytes) -> str:
    text = bytes(raw).hex()
    if text.endswith("f"):
        text = text[:-1]
    if text and not text.isdigit():
        raise CreditCardFormatError("not packed BCD digits")
    return text


def _pack(values: List[bytes]) -> bytes:
    while values and not values[-1]:
        values = values[:-1]  # trailing empty fields may be omitted
    out = b""
    for value in values:
        if len(value) > 255:
            raise CreditCardFormatError("field longer than 255 bytes")
        out += bytes([len(value)]) + value
    return out


def _unpack(raw: bytes, count: int) -> List[bytes]:
    values, offset = [], 0
    while offset < len(raw):
        size = raw[offset]
        offset += 1
        if offset + size > len(raw) or len(values) == count:
            raise CreditCardFormatError("malformed credit card fields")
        values.append(raw[offset:offset + size])
        offset += size
    return values + [b""] * (count - len(values))


def _text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CreditCardFormatError("text field is not valid UTF-8") from exc


def _encode_fields(values: Dict[str, str], names, digit_names) -> bytes:
    return _pack([encode_digits(values.get(n, "")) if n in digit_names
                  else values.get(n, "").encode("utf-8") for n in names])


def _decode_fields(raw: bytes, names, digit_names) -> Dict[str, str]:
    values = _unpack(bytes(raw), len(names))
    return {n: decode_digits(v) if n in digit_names else _text(v) for n, v in zip(names, values)}


def encode_label(descriptor: str = "", name: str = "", first_digits: str = "", last_digits: str = "") -> bytes:
    label = _encode_fields(
        {"descriptor": descriptor, "name": name, "first_digits": first_digits, "last_digits": last_digits},
        LABEL_FIELDS, LABEL_DIGIT_FIELDS
    )
    if len(label) > MAX_LABEL_BYTES:
        raise CreditCardFormatError(f"label longer than {MAX_LABEL_BYTES} bytes")
    return label


def decode_label(raw: bytes) -> Dict[str, str]:
    """Return a dict with keys descriptor, name, first_digits, last_digits."""
    return _decode_fields(raw, LABEL_FIELDS, LABEL_DIGIT_FIELDS)


def encode_secret(number: str = "", exp: str = "", csc: str = "",
                  given_name: str = "", additional_name: str = "", family_name: str = "") -> bytes:
    return _encode_fields(
        {"number": number, "exp": exp, "csc": csc,
         "given_name": given_name, "additional_name": additional_name, "family_name": family_name},
        SECRET_FIELDS, SECRET_DIGIT_FIELDS
    )


def decode_secret(raw: bytes) -> Dict[str, str]:
    """Return a dict with keys number, exp, csc, given_name, additional_name, family_name."""
    return _decode_fields(raw, SECRET_FIELDS, SECRET_DIGIT_FIELDS)


def masked_number(first_digits: str, last_digits: str) -> str:
    """e.g. "1234 **** **** 5678"."""
    return " **** **** ".join(d for d in (first_digits, last_digits) if d)


def label_title(label_dict: Dict[str, str]) -> str:
    """Label shown to the user, e.g. "Personal - John Doe - 1234 **** **** 5678"."""
    parts = (label_dict.get("descriptor", ""), label_dict.get("name", ""),
             masked_number(label_dict.get("first_digits", ""), label_dict.get("last_digits", "")))
    return " - ".join(p for p in parts if p) or "Credit card"


def get_label_dict(header: dict) -> Optional[Dict[str, str]]:
    """Decode the credit card label of a secret header (from 'label_list'), None if malformed."""
    try:
        return decode_label(bytes(header.get('label_list', [])))
    except (CreditCardFormatError, ValueError, TypeError):
        return None


def format_number(number: str) -> str:
    """Group digits by 4 for display: "1234567812345678" -> "1234 5678 1234 5678"."""
    return " ".join(number[i:i + 4] for i in range(0, len(number), 4))


def normalize_number(number: str) -> str:
    """Remove the separators (spaces, dashes) a user may type in a card number."""
    return "".join(c for c in number if c not in " -")


def build_credit_card(descriptor: str, name: str, number: str, exp_month: str, exp_year: str,
                      csc: str) -> Tuple[bytes, bytes]:
    """Validate user input and return the encoded (label, secret).

    Raises ValueError with a user-friendly message if a field is invalid.
    The card number is required, all other fields are optional (expiry month and
    year must be both set or both empty).
    """
    descriptor = (descriptor or "").strip()
    name = (name or "").strip()
    number = normalize_number((number or "").strip())
    exp_month = (exp_month or "").strip()
    exp_year = (exp_year or "").strip()
    csc = (csc or "").strip()

    def is_digits(s):
        return s.isascii() and s.isdigit()

    if not number:
        raise ValueError("The card number is required.")
    if not is_digits(number) or not (MIN_NUMBER_DIGITS <= len(number) <= MAX_NUMBER_DIGITS):
        raise ValueError(f"The card number must have {MIN_NUMBER_DIGITS} to {MAX_NUMBER_DIGITS} digits.")
    if exp_month or exp_year:
        if not (is_digits(exp_month) and len(exp_month) == 2 and 1 <= int(exp_month) <= 12):
            raise ValueError("The expiry month must have 2 digits, from 01 to 12.")
        if not (is_digits(exp_year) and len(exp_year) == 2):
            raise ValueError("The expiry year must have 2 digits (YY).")
    exp = exp_month + exp_year
    if csc and not (is_digits(csc) and MIN_CSC_DIGITS <= len(csc) <= MAX_CSC_DIGITS):
        raise ValueError(f"The security code must have {MIN_CSC_DIGITS} to {MAX_CSC_DIGITS} digits.")

    try:
        label = encode_label(descriptor, name, number[:NB_MASK_DIGITS], number[-NB_MASK_DIGITS:])
    except CreditCardFormatError:
        raise ValueError(f"Label and cardholder name are too long "
                         f"(max {MAX_LABEL_BYTES - 4 - 2 * 2} bytes in total)!")
    secret = encode_secret(number, exp, csc)
    return label, secret
