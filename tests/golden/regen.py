"""Regenerate the QTI 1.2 reference hashes from the README examples."""

import hashlib
import json
import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from qtimaker.config import Config
from qtimaker.qti import QTI
from qtimaker.quiz import Quiz

ROOT = Path(__file__).parent
INPUTS = sorted((ROOT / "inputs").glob("*.txt"))
EXPECTED = ROOT / "expected.json"


def build_archive(path):
    stream = BytesIO()
    QTI(Quiz(path.read_text(encoding="utf-8"), config=Config())).write(stream)
    return ZipFile(stream)


def hashes(path):
    with build_archive(path) as archive:
        result = {}
        for member in archive.namelist():
            data = re.sub(
                rb"(?<=<imsmd:dateTime>).*?(?=</imsmd:dateTime>)",
                b"DATE",
                archive.read(member),
                flags=re.DOTALL,
            )
            result[member] = hashlib.sha256(data).hexdigest()
        return result


if __name__ == "__main__":
    expected = {path.name: hashes(path) for path in INPUTS}
    EXPECTED.write_text(json.dumps(expected, indent=2, sort_keys=True) + "\n", encoding="utf-8")
