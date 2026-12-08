"""Resource bounds and safe generated asset references."""
from pathlib import Path

MAX_ASSETS = 30
MAX_CELLS = 2000
MAX_PIXELS = 12_000_000


def validate_manifest(manifest, root):
    root = Path(root).resolve()
    for asset in manifest["assets"]:
        if asset["kind"] not in {"figure", "table"}:
            raise ValueError("unknown asset type")
        if asset["page"] is not None and asset["page"] < 1:
            raise ValueError("invalid source page")
        for key in ("file", "chart"):
            if not asset.get(key):
                continue
            p = (root / asset[key]).resolve()
            if not p.is_relative_to(root) or not p.is_file():
                raise ValueError("missing or unsafe asset reference")
    return True
