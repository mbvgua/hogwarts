"""
password hashing.

uses pwdlib (the maintained successor to passlib) with bcrypt. the password is
never stored or logged in plain text - only the resulting hash goes into the
database, and login compares against that hash.
"""

from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher

# create password hasher using argon2 with recommended settings
hashing_algo = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """hash a plain text password for storage."""

    return hashing_algo.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    check a plain text password against a stored hash. returns False rather
    than raising when the stored value is malformed, so a corrupt row cannot
    turn into a 500 on the login page.
    """

    if not hashed_password:
        return False

    try:
        return hashing_algo.verify(plain_password, hashed_password)
    except Exception as e:
        return False
