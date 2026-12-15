"""Password vault locked with a master password."""
import sys, os, json, base64, getpass
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
VAULT_FILE = "vault.dat"
def make_key(master, salt):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32,
                     salt=salt, iterations=390_000)
    return base64.urlsafe_b64encode(kdf.derive(master.encode()))
def ask_hidden(prompt):
    try:
        return getpass.getpass(prompt)
    except EOFError:
        return ""
def load_vault(master):
    if not os.path.exists(VAULT_FILE):
        return {}, os.urandom(16)
    raw = open(VAULT_FILE, "rb").read()
    cipher = Fernet(make_key(master, raw[:16]))
    try:
        entries = json.loads(cipher.decrypt(raw[16:]))
    except InvalidToken:
        sys.exit("Wrong master password.")
    return entries, raw[:16]
args = sys.argv[1:]
if not args or args[0] not in ("add", "get", "list"):
    sys.exit("Use: vault.py add|get|list [name]")
command = args[0]
name = args[1] if len(args) > 1 else ""
master = ask_hidden("Master password: ")
entries, salt = load_vault(master)

if command == "list":
    for saved in sorted(entries):
        print(saved)
    print(len(entries), "entries (passwords hidden)")
elif not name or name.startswith("--"):
    sys.exit("Give a login name, e.g. gmail.")
elif command == "add":
    password = ask_hidden("Password to save: ")
    entries[name] = password
    cipher = Fernet(make_key(master, salt))
    token = cipher.encrypt(json.dumps(entries).encode())
    open(VAULT_FILE, "wb").write(salt + token)
    print(f"Saved '{name}'.", len(entries), "entries")
elif name not in entries:
    sys.exit(f"No entry named '{name}'.")
else:
    print("Password:", entries[name])
