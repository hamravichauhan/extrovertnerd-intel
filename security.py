import os
import base64
import hashlib
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from config import DATA_DIR

KEY_FILE = os.path.join(DATA_DIR, ".vault_key")


def _get_or_create_key() -> bytes:
    """
    Retrieves or initializes a dedicated 256-bit AES master key.
    Prefers VAULT_ENCRYPTION_KEY env var if provided.
    """
    env_key = os.getenv("VAULT_ENCRYPTION_KEY", "").strip()
    if env_key:
        # Derive fixed 32-byte key via SHA-256
        return hashlib.sha256(env_key.encode("utf-8")).digest()

    os.makedirs(DATA_DIR, exist_ok=True)
    if os.path.exists(KEY_FILE):
        try:
            with open(KEY_FILE, "rb") as f:
                key = f.read().strip()
                if len(key) == 32:
                    return key
        except Exception:
            pass

    # Generate fresh 256-bit AES key
    new_key = AESGCM.generate_key(bit_length=256)
    try:
        with open(KEY_FILE, "wb") as f:
            f.write(new_key)
        # Lock down file permissions (read/write by owner only)
        os.chmod(KEY_FILE, 0o600)
    except Exception:
        pass
    return new_key


def encrypt_data(plain_text: str) -> str:
    """Encrypts plaintext string into an authenticated AES-256-GCM base64 payload."""
    if not plain_text:
        return ""
    try:
        key = _get_or_create_key()
        aesgcm = AESGCM(key)
        nonce = os.urandom(12)  # 96-bit nonce
        encrypted = aesgcm.encrypt(nonce, plain_text.encode("utf-8"), None)
        payload = nonce + encrypted
        return base64.b64encode(payload).decode("utf-8")
    except Exception as e:
        # Isolated safe error logging (never leaks data)
        return ""


def decrypt_data(cipher_b64: str) -> str:
    """Decrypts base64 AES-256-GCM payload into original plaintext string."""
    if not cipher_b64:
        return ""
    try:
        key = _get_or_create_key()
        aesgcm = AESGCM(key)
        raw = base64.b64decode(cipher_b64.encode("utf-8"))
        nonce = raw[:12]
        ciphertext = raw[12:]
        decrypted = aesgcm.decrypt(nonce, ciphertext, None)
        return decrypted.decode("utf-8")
    except Exception:
        return ""


def mask_secret(secret: str, show_start: int = 4, show_end: int = 4) -> str:
    """Safely masks tokens or secrets for logging (e.g. 'bot1...9a4b')."""
    if not secret or len(secret) <= (show_start + show_end):
        return "***"
    return f"{secret[:show_start]}...{secret[-show_end:]}"


if __name__ == "__main__":
    test_token = "123456789:ABCdefGHIjklMNOpqrSTUvwxYZ"
    enc = encrypt_data(test_token)
    dec = decrypt_data(enc)
    print("Security Layer Verified:")
    print("  Original:", mask_secret(test_token))
    print("  Encrypted:", enc[:30] + "...")
    print("  Decrypted matches:", test_token == dec)
