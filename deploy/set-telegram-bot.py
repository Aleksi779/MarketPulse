"""Update the shared bot token from stdin on the Azure VM."""
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen


def main() -> int:
    token = sys.stdin.readline().strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{30,}", token):
        print("Invalid token format.")
        return 1
    try:
        with urlopen(f"https://api.telegram.org/bot{token}/getMe", timeout=15) as response:
            data = json.load(response)
        username = (data.get("result") or {}).get("username", "")
        if not data.get("ok") or username.casefold() != "parserstestbot":
            print("The token does not belong to @ParsersTestbot.")
            return 1
    except Exception:
        print("Telegram could not verify the token. No settings were changed.")
        return 1

    path = Path("/etc/marketpulse.env")
    content = path.read_text(encoding="utf-8")
    for key, value in (("TELEGRAM_BOT_TOKEN", token), ("TELEGRAM_BOT_USERNAME", username)):
        line = f"{key}={value}"
        pattern = rf"(?m)^{key}=.*$"
        if re.search(pattern, content):
            content = re.sub(pattern, lambda _: line, content)
        else:
            content = content.rstrip("\n") + "\n" + line + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = output.name
            os.chmod(temporary, 0o600)
            output.write(content)
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary:
            os.unlink(temporary)
    print("Shared Telegram bot configured.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
