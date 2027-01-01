"""Write an app's first settings file, so it never starts without a login."""

import base64
import hashlib
import os
import pathlib
import sys

app = sys.argv[1]

if app == "bazarr":
    path = pathlib.Path("/config/config/config.yaml")
    text = f"auth:\n  apikey: {os.environ['API_KEY']}\n"
else:
    path = pathlib.Path("/config/qBittorrent/qBittorrent.conf")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha512", os.environ["PASSWORD"].encode(), salt, 100_000)
    hashed = f"{base64.b64encode(salt).decode()}:{base64.b64encode(digest).decode()}"
    text = rf"""[BitTorrent]
Session\DefaultSavePath=/media/downloads
Session\Interface=tun0
Session\InterfaceName=tun0

[LegalNotice]
Accepted=true

[Preferences]
WebUI\LocalHostAuth=false
WebUI\Username=admin
WebUI\Password_PBKDF2="@ByteArray({hashed})"
"""

if not path.exists():
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    print("wrote", path)
