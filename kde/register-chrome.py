"""Install the selected Chrome popup and whitelist only its per-install extension ID."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

os.umask(0o077)
home = Path.home()
base = home / ".local/lib/icp"
dest = base / "chrome"
src = Path(__file__).resolve().parents[1] / "chrome"
dest.mkdir(exist_ok=True)
manifest = json.loads((src / "manifest.json").read_text())
if (dest / "manifest.json").exists():
    public = base64.b64decode(json.loads((dest / "manifest.json").read_text())["key"], validate=True)
else:
    # Chrome uses a public key to give an unpacked extension a stable ID.
    private = subprocess.check_output(["/usr/bin/openssl", "genrsa", "2048"])
    public = subprocess.check_output(["/usr/bin/openssl", "rsa", "-pubout", "-outform", "DER"],
                                     input=private, stderr=subprocess.DEVNULL)
    del private
manifest["key"] = base64.b64encode(public).decode()
ext_id = hashlib.sha256(public).hexdigest()[:32].translate(
    str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
origin = f"chrome-extension://{ext_id}/"
for name in ["popup.html", "popup.js"]:
    shutil.copyfile(src / name, dest / name)
(dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
launcher = base / "bin/chrome-host"
launcher.write_text(f'''#!/bin/sh
set -eu
umask 077
ulimit -c 0
[ "$1" = "{origin}" ] || exit 1
export PATH=/usr/bin:/bin
export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
exec "$HOME/.local/lib/icp/bin/python" -I -m icp.chrome
''')
launcher.chmod(0o700)
hosts = home / ".config/google-chrome/NativeMessagingHosts"
hosts.mkdir(parents=True, exist_ok=True)
config = {"name": "org.icp.kde", "description": "iCloud Passwords for KDE", "type": "stdio",
          "path": str(launcher), "allowed_origins": [origin]}
(hosts / "org.icp.kde.json").write_text(json.dumps(config, indent=2) + "\n")
print(dest, ext_id)
