from __future__ import annotations

from school_hiring import create_app


def test_non_production_preview_can_be_embedded(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "X-Frame-Options" not in response.headers
    assert "frame-ancestors" not in response.headers["Content-Security-Policy"]


def test_production_denies_iframe_embedding(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "APP_ENV": "production",
            "SECRET_KEY": "0123456789abcdef0123456789abcdef",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'headers.db'}",
            "RATELIMIT_ENABLED": False,
            "AUTO_CREATE_DB": True,
        }
    )
    response = app.test_client().get("/health")
    assert response.status_code == 200
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
