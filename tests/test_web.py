from io import BytesIO
from pathlib import PurePosixPath
from unittest.mock import Mock
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from qtimaker.config import Config
from qtimaker.web.app import app
from qtimaker.web.routes import questions


@pytest.fixture
def client():
    with TestClient(app) as client:
        yield client


def test_home_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Generate Quiz" in response.text


@pytest.fixture
def quiz():
    return {
        "title": "Smoke Quiz",
        "questions": [
            {
                "id": "q1",
                "type": "multiple_choice",
                "text": "What is 2+3?",
                "choices": ["6", "1", "5", "7"],
                "correct_answer": 2,
            },
            {"id": "q2", "type": "essay", "text": "Explain addition."},
        ],
    }


def test_generate_quiz(client, quiz):
    response = client.post("/api/quiz/generate", json=quiz)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(response.content)) as archive:
        names = archive.namelist()
        assert len(names) == 4
        assert "imsmanifest.xml" in names
        assert "non_cc_assessments/" in names
        assert any(name.endswith("/assessment_meta.xml") for name in names)
        assert sum(PurePosixPath(name).match("qtimaker_assessment_*.xml") for name in names) == 1


def test_empty_quiz(client):
    response = client.post("/api/quiz/generate", json={"title": "T", "questions": []})
    assert response.status_code == 400


def test_web_uses_qti_12(client, quiz):
    response = client.post("/api/quiz/generate", json=dict(quiz, qti_version="2.1"))
    assert response.status_code == 200
    with ZipFile(BytesIO(response.content)) as archive:
        assert "non_cc_assessments/" in archive.namelist()


@pytest.mark.parametrize("document_id", ["..", "/etc", "../qtimaker"])
def test_invalid_document_id(client, monkeypatch, tmp_path, document_id):
    monkeypatch.setattr(questions, "UPLOAD_DIR", tmp_path)
    response = client.post("/api/questions/generate", json={"document_id": document_id})
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid document id"


@pytest.mark.parametrize("count", [None, 0, 2])
def test_missing_or_ambiguous_document(client, monkeypatch, tmp_path, count):
    monkeypatch.setattr(questions, "UPLOAD_DIR", tmp_path)
    document_id = str(uuid4())
    directory = tmp_path / document_id
    if count is not None:
        directory.mkdir()
        for index in range(count):
            (directory / f"example{index}.txt").touch()
    response = client.post("/api/questions/generate", json={"document_id": document_id})
    assert response.status_code == 404


def test_upload_writes_content_md(client, monkeypatch, tmp_path):
    from qtimaker.web.routes import upload as upload_route
    from qtimaker.web.services.docling_service import DoclingService

    fixed = "Fixed extracted content. " * 20

    async def fake_parse(self, file_path):
        return {
            "document_key": "doc_example",
            "content": fixed,
            "method": "docling",
            "file_type": ".md",
        }

    monkeypatch.setattr(DoclingService, "parse_document", fake_parse)
    monkeypatch.setattr(upload_route, "UPLOAD_DIR", tmp_path)
    response = client.post(
        "/api/upload/documents",
        files={"file": ("example.md", b"# Example\n\nSome content.", "text/markdown")},
    )
    assert response.status_code == 200
    document_id = response.json()["document_id"]
    assert (tmp_path / document_id / "content.md").read_text(encoding="utf-8") == fixed


@pytest.mark.parametrize("name", ["content.md", "Content.MD"])
def test_upload_refuses_the_reserved_content_name(client, monkeypatch, tmp_path, name):
    from qtimaker.web.routes import upload as upload_route

    monkeypatch.setattr(upload_route, "UPLOAD_DIR", tmp_path)
    response = client.post(
        "/api/upload/documents",
        files={"file": (name, b"# Example", "text/markdown")},
    )
    assert response.status_code == 400
    assert "reserved" in response.json()["detail"]
    assert list(tmp_path.iterdir()) == []


def test_web_ignores_local_code_settings(client, monkeypatch, tmp_path, quiz):
    Config._config_path.write_text("run_code_blocks = true\n", encoding="utf-8")
    marker = tmp_path / "marker"
    load = Mock()
    monkeypatch.setattr(Config, "load", load)

    def record_execution(*args, **kwargs):
        marker.touch()
        pytest.fail("Web quiz generation attempted to run a subprocess")

    monkeypatch.setattr("subprocess.run", record_execution)
    essay = quiz["questions"][1]
    essay["text"] = "Explain.\n____\n\n```{.python3 .run}\n# example\n```"
    response = client.post("/api/quiz/generate", json={"title": "Essay", "questions": [essay]})
    assert not marker.exists()
    load.assert_not_called()
    assert response.status_code == 200


def test_line_break_stays_in_question_text(client, quiz):
    quiz["questions"][0]["text"] += "\n*a) injected"
    response = client.post("/api/quiz/generate", json=quiz)
    assert response.status_code == 200
    with ZipFile(BytesIO(response.content)) as archive:
        (name,) = [n for n in archive.namelist() if PurePosixPath(n).match("qtimaker_assessment_*.xml")]
        root = ElementTree.fromstring(archive.read(name))
    presentation = root.find(".//{*}presentation")
    prompt = presentation.find("./{*}material/{*}mattext")
    assert "injected" in prompt.text
    choices = presentation.findall(".//{*}response_label")
    assert len(choices) == 4
    assert all("injected" not in "".join(choice.itertext()) for choice in choices)


def test_home_page_with_legacy_templates(client, monkeypatch):
    from fastapi.responses import HTMLResponse

    from qtimaker.web.app import templates

    def legacy_response(name, context):
        assert name == "index.html"
        assert context["request"].url.path == "/"
        return HTMLResponse("Generate Quiz")

    monkeypatch.setattr(templates, "TemplateResponse", legacy_response)
    assert client.get("/").status_code == 200
