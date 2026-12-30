from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from qtimaker.web.app import app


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
