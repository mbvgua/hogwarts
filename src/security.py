"""temporary compatibility shim so the test suite can import hash_password."""

from src.utils.passwords import hash_password, verify_password  # noqa: F401
