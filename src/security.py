"""
password hashing.

uses pwdlib (the maintained successor to passlib) with bcrypt. the password is
never stored or logged in plain text - only the resulting hash goes into the
database, and login compares against that hash.
"""

from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher

# a single shared instance. bcrypt cost defaults to 12 in pwdlib, which is a
# sensible balance between login latency and resistance to offline cracking.
password_hash = PasswordHash((BcryptHasher(),))


def get_password_hash(password: str) -> str:
    """hash a plain text password for storage."""

    return password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    check a plain text password against a stored hash. returns False rather
    than raising when the stored value is malformed, so a corrupt row cannot
    turn into a 500 on the login page.
    """

    if not hashed_password:
        return False

    try:
        return password_hash.verify(plain_password, hashed_password)
    except Exception:
        return False
