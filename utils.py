from cryptography.fernet import Fernet
from config import settings

try:
    cipher_suite = Fernet(settings.SECRET_KEY_CRYPT.encode())
except Exception:
    fake_key = Fernet.generate_key()
    cipher_suite = Fernet(fake_key)

def encrypt_token(plain_token: str) -> str:
    if not plain_token:
        return ""
    return cipher_suite.encrypt(plain_token.encode()).decode()

def decrypt_token(encrypted_token: str) -> str:
    if not encrypted_token:
        return ""
    return cipher_suite.decrypt(encrypted_token.encode()).decode()