import json
import os
import tempfile
from pathlib import Path
from cryptography.fernet import Fernet
from app.core.config import get_settings


def identity_cipher():
    directory = Path(get_settings().interview_identity_dir)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / "descriptor.key"
    if not path.exists():
        handle, temporary = tempfile.mkstemp(dir=directory)
        try:
            with os.fdopen(handle, "wb") as output:
                output.write(Fernet.generate_key())
                output.flush()
                os.fsync(output.fileno())
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass
        finally:
            Path(temporary).unlink(missing_ok=True)
    return Fernet(path.read_bytes())


def encrypt_descriptor(descriptor):
    return identity_cipher().encrypt(json.dumps(descriptor, separators=(",", ":")).encode())


def decrypt_descriptor(value):
    return json.loads(identity_cipher().decrypt(value))
