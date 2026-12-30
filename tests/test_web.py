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
