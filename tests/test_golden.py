import json
import shutil
import subprocess
from fnmatch import fnmatch

import pytest
from golden.regen import EXPECTED, INPUTS, ROOT, build_archive, hashes

REFERENCE = json.loads(EXPECTED.read_text(encoding="utf-8"))
SCHEMA = ROOT / ".cache" / "ims_qtiasiv1p2p1.xsd"
pytestmark = pytest.mark.parametrize("path", INPUTS, ids=lambda path: path.stem)


def test_archive_hashes(path):
    assert {item.name for item in INPUTS} == set(REFERENCE)
    assert hashes(path) == REFERENCE[path.name]


def test_assessment_schema(path, tmp_path, monkeypatch):
    if not shutil.which("xmllint") or not SCHEMA.is_file():
        pytest.skip("Requires xmllint and the cached IMS QTI 1.2 schema")
    # The IMS schema imports xml.xsd. Allow a local XML catalog for offline validation.
    catalog = SCHEMA.with_name("catalog.xml")
    if catalog.is_file():
        monkeypatch.setenv("XML_CATALOG_FILES", catalog.as_uri())
    with build_archive(path) as archive:
        (member,) = [
            name for name in archive.namelist() if fnmatch(name, "*_assessment_*/qtimaker_assessment_*.xml")
        ]
        assessment = tmp_path / "assessment.xml"
        assessment.write_bytes(archive.read(member))
    subprocess.run(["xmllint", "--nonet", "--noout", "--schema", SCHEMA, assessment], check=True)
