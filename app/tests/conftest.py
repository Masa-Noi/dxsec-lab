import os
import secrets

os.environ.setdefault("SECRET_KEY", secrets.token_hex(32))
