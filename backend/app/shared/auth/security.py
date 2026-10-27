from hashlib import scrypt, sha256
from hmac import compare_digest
from secrets import token_bytes

def hash_password(password: str) -> str:
    salt = token_bytes(16)
    digest = scrypt(password.encode(), salt=salt, n=32768, r=8, p=3, dklen=64, maxmem=64 * 1024 * 1024)
    return f"scrypt${salt.hex()}${digest.hex()}"

def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, salt, expected = password_hash.split("$")
        if algorithm != "scrypt":
            return False
        digest = scrypt(password.encode(), salt=bytes.fromhex(salt), n=32768, r=8, p=3, dklen=64, maxmem=64 * 1024 * 1024)
        return compare_digest(digest.hex(), expected)
    except (ValueError, TypeError):
        return False

def hash_token(token: str) -> str:
    return sha256(token.encode()).hexdigest()
