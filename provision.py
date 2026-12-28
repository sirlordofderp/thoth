"""The companion requires no private runtime archives."""
from hashlib import sha256
from pathlib import Path
ROOT = Path(__file__).resolve().parent
RECEIPT = ROOT / "compiler.json"

def digest(data):
    return sha256(data).hexdigest()
