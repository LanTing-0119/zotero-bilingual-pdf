from pathlib import Path

from fastapi.testclient import TestClient

from bilingual_pdf_service.main import create_app


class FakeSecrets:
    def __init__(self):
        self.values: dict[str, str] = {}

    def get(self, account: str) -> str | None:
        return self.values.get(account)

    def set(self, account: str, value: str) -> None:
        self.values[account] = value


def test_create_cancel_retry_batch(tmp_path: Path) -> None:
    pdf = tmp_path / "paper.pdf"
    pdf.touch()
    app = create_app(tmp_path / "data", start_worker=False, secret_store=FakeSecrets())
    with TestClient(app) as client:
        response = client.post(
            "/jobs",
            json={
                "items": [
                    {
                        "source_path": str(pdf),
                        "zotero_attachment_id": 2,
                        "zotero_parent_id": 1,
                        "title": "Paper",
                    }
                ]
            },
        )
        assert response.status_code == 201
        job_id = response.json()["jobs"][0]["id"]
        assert client.delete(f"/jobs/{job_id}").json()["status"] == "cancelled"
        assert client.post(f"/jobs/{job_id}/retry").json()["status"] == "queued"
        client.delete(f"/jobs/{job_id}")
        assert client.delete("/jobs").json() == {"deleted": 1}
        assert client.get(f"/jobs/{job_id}").status_code == 404
