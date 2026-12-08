"""Extract source metadata without network lookups."""
import hashlib
import re
from pathlib import Path

DOI = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.IGNORECASE)


def metadata(path, text):
    return {
        "source": Path(path).name,
        "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
        "doi_candidates": sorted({m.rstrip(".,;)") for m in DOI.findall(text)}),
    }
