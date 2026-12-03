"""Passwords derived from a Seedkeeper master password (secret type 0x91).

The card computes HMAC-SHA512(key = salt, message = master_password)
(applet INS 0xAF, pysatochip seedkeeper_derive_master_password) and signs the 64-byte
result with its authentikey. Everything here is pure computation around that result:

- build_salt(): "pwgen-v1" | SHA-256(domain) | SHA-256(login) | counter (8 bytes, big endian)
- render(): the 64 bytes as a password string (LessPass rendering) or a BIP39 mnemonic.

The same master password, domain, login, counter, type and length always give the same
password. This must stay byte-for-byte compatible with the other implementations
(seedkeeper-agent derivation.py, see its specification-password-derivation.md).
"""

import hashlib
import string

from mnemonic import Mnemonic

SALT_VERSION = b"pwgen-v1"
MAX_SALT_BYTES = 128  # applet: the HMAC key may not exceed the SHA-512 block size
DERIVED_SIZE = 64
MAX_COUNTER = 2 ** 64 - 1

# Password type: 0 is a BIP39 mnemonic, 1-15 a mask of the character sets below.
TYPE_BIP39 = 0
LOWERCASE, UPPERCASE, DIGITS, SYMBOLS = 0x1, 0x2, 0x4, 0x8
CHARSETS = (
    (LOWERCASE, string.ascii_lowercase),
    (UPPERCASE, string.ascii_uppercase),
    (DIGITS, string.digits),
    (SYMBOLS, string.punctuation),  # !"#$%&'()*+,-./:;<=>?@[\]^_`{|}~
)
DEFAULT_TYPE = LOWERCASE | UPPERCASE | DIGITS | SYMBOLS  # 15

MIN_PASSWORD_LENGTH = 4
MAX_PASSWORD_LENGTH = 64
DEFAULT_PASSWORD_LENGTH = 16
BIP39_WORDS = {12: 16, 18: 24, 24: 32}  # words -> bytes of entropy
DEFAULT_BIP39_WORDS = 12


def validate_params(domain: str, login: str, counter: int, ptype: int, length: int) -> None:
    """Raise ValueError with a user-readable message if a parameter is invalid."""
    if not isinstance(domain, str) or not domain:
        raise ValueError("Domain is empty")
    if not isinstance(login, str):
        raise ValueError("Login must be a string")
    if not isinstance(counter, int) or isinstance(counter, bool) or not 0 <= counter <= MAX_COUNTER:
        raise ValueError("Counter must be an integer between 0 and 2^64-1")
    if not isinstance(ptype, int) or isinstance(ptype, bool) or not 0 <= ptype <= 15:
        raise ValueError("Type must be an integer between 0 and 15")
    if not isinstance(length, int) or isinstance(length, bool):
        raise ValueError("Length must be an integer")
    if ptype == TYPE_BIP39:
        if length not in BIP39_WORDS:
            raise ValueError("A BIP39 mnemonic has 12, 18 or 24 words")
    elif not MIN_PASSWORD_LENGTH <= length <= MAX_PASSWORD_LENGTH:
        raise ValueError(f"Length must be between {MIN_PASSWORD_LENGTH} and {MAX_PASSWORD_LENGTH}")


def build_salt(domain: str, login: str, counter: int) -> bytes:
    """80 bytes: version, SHA-256 of the UTF-8 domain and login, counter (unsigned, big endian)."""
    if not 0 <= counter <= MAX_COUNTER:
        raise ValueError("Counter out of range")
    return (SALT_VERSION + hashlib.sha256(domain.encode("utf-8")).digest()
            + hashlib.sha256(login.encode("utf-8")).digest() + counter.to_bytes(8, "big"))


def enabled_sets(mask: int):
    return [chars for bit, chars in CHARSETS if mask & bit]


def render_password(derived: bytes, mask: int, length: int) -> str:
    """LessPass rendering (renderPassword): the bytes, read as one big-endian integer, are
    consumed by repeated divmod. length - n characters from the joined sets, then one
    character of each of the n enabled sets, each inserted at a position also drawn from
    the integer, so every enabled set appears at least once."""
    sets = enabled_sets(mask)
    if not sets:
        raise ValueError("No character set enabled")
    if length < len(sets):
        raise ValueError("Password shorter than the number of character sets")
    charset = "".join(sets)
    entropy = int.from_bytes(derived, "big")
    password = ""
    for _ in range(length - len(sets)):
        entropy, r = divmod(entropy, len(charset))
        password += charset[r]
    extra = ""
    for chars in sets:
        entropy, r = divmod(entropy, len(chars))
        extra += chars[r]
    for char in extra:
        # LessPass divides by len(password), which is 0 when length equals the number of
        # sets: the first character then simply goes at position 0.
        if password:
            entropy, r = divmod(entropy, len(password))
        else:
            r = 0
        password = password[:r] + char + password[r:]
    return password


def render_bip39(derived: bytes, words: int) -> str:
    """BIP39 mnemonic (English) of the first 16, 24 or 32 bytes."""
    size = BIP39_WORDS.get(words)
    if size is None:
        raise ValueError("A BIP39 mnemonic has 12, 18 or 24 words")
    return Mnemonic("english").to_mnemonic(bytes(derived[:size]))


def render(derived: bytes, ptype: int, length: int) -> str:
    if len(derived) != DERIVED_SIZE:
        raise ValueError(f"Expected {DERIVED_SIZE} derived bytes, got {len(derived)}")
    if ptype == TYPE_BIP39:
        return render_bip39(derived, length)
    return render_password(derived, ptype, length)
