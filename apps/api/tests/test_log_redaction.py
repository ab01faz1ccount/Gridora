"""The secret of a share link must not end up in the access log."""

from __future__ import annotations

import logging

from fastapi import FastAPI

from gridora_api.core.middleware import loggable_path

from .conftest import ScanningClient


def test_the_secret_is_replaced_in_logged_paths() -> None:
    assert (
        loggable_path("/api/v1/shared/AbC-123_xyz/sheets/s1/cells")
        == "/api/v1/shared/[secret]/sheets/s1/cells"
    )
    assert loggable_path("/api/v1/shared/AbC-123_xyz") == "/api/v1/shared/[secret]"
    assert loggable_path("/api/v1/workbooks/abc") == "/api/v1/workbooks/abc"


def test_a_request_with_a_secret_is_logged_without_it(app: FastAPI, caplog) -> None:  # type: ignore[no-untyped-def]
    token = "S3CR3T-VALUE-THAT-MUST-NOT-BE-LOGGED-0123456789"
    with caplog.at_level(logging.INFO):
        ScanningClient(app, base_url="https://testserver", raise_server_exceptions=False).get(
            f"/api/v1/shared/{token}"
        )
    # only the app's own access log (the test client has a logger that prints the URL it was given)
    lines = [r.getMessage() for r in caplog.records if "request_id=" in r.getMessage()]
    text = " ".join(lines)
    assert "path=/api/v1/shared/[secret]" in text and token not in text
