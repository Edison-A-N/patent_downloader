from unittest.mock import Mock

import requests
import pytest

from patent_downloader.downloader import PatentDownloader
from patent_downloader.exceptions import DownloadFailedError


def make_response(
    url: str,
    *,
    status_code: int = 200,
    content: bytes = b"",
    content_type: str = "text/html; charset=utf-8",
) -> requests.Response:
    response = requests.Response()
    response.status_code = status_code
    response._content = content
    response.url = url
    response.headers["content-type"] = content_type
    response.request = requests.Request("GET", url).prepare()
    return response


def test_normalize_patent_candidates_adds_kind_code_variants() -> None:
    downloader = PatentDownloader()

    candidates = downloader._normalize_patent_candidates(" patent/WO2026015868 ")

    assert candidates == [
        "WO2026015868",
        "WO2026015868A1",
        "WO2026015868A2",
        "WO2026015868B1",
        "WO2026015868B2",
    ]


def test_fetch_patent_page_uses_kind_code_fallback() -> None:
    downloader = PatentDownloader()

    downloader.session.get = Mock(
        side_effect=[
            make_response("https://patents.google.com/patent/WO2026015868/en", status_code=404),
            make_response(
                "https://patents.google.com/patent/WO2026015868A1/en",
                content=b"<html><head><title>ok</title></head><body></body></html>",
            ),
        ]
    )

    response = downloader._fetch_patent_page("WO2026015868")

    assert response.url == "https://patents.google.com/patent/WO2026015868A1/en"


def test_retrieve_pdf_link_rejects_html_and_uses_verified_storage_pdf() -> None:
    downloader = PatentDownloader()
    patent_page = make_response(
        "https://patents.google.com/patent/WO2026015868A1/en",
        content=(
            b"<html><head>"
            b'<link rel="canonical" href="https://patents.google.com/patent/WO2026015868A1/en">'
            b"</head><body>"
            b'<a href="/download?format=pdf">Download PDF</a>'
            b"</body></html>"
        ),
    )

    downloader.session.get = Mock(
        side_effect=[
            make_response(
                "https://patents.google.com/download?format=pdf",
                content=b"<!doctype html><html>not a pdf</html>",
            ),
            make_response(
                "https://patentimages.storage.googleapis.com/pdfs/WO2026015868A1.pdf",
                content=b"%PDF-1.7 test pdf bytes",
                content_type="application/pdf",
            ),
        ]
    )

    pdf_link = downloader._retrieve_pdf_link("WO2026015868", patent_page)

    assert pdf_link == "https://patentimages.storage.googleapis.com/pdfs/WO2026015868A1.pdf"


def test_download_pdf_data_rejects_non_pdf_response() -> None:
    downloader = PatentDownloader()
    downloader.session.get = Mock(
        return_value=make_response(
            "https://example.com/not-a-pdf",
            content=b"<html>still html</html>",
        )
    )

    with pytest.raises(DownloadFailedError, match="Refusing to save non-PDF response"):
        downloader._download_pdf_data(
            "https://example.com/not-a-pdf",
            "WO2026015868A1",
            "https://patents.google.com/patent/WO2026015868A1/en",
        )
