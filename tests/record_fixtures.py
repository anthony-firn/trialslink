"""Re-record tests/fixtures/edmd.jsonl from the live APIs. The only test file that uses the network.

    python tests/record_fixtures.py

Records one small ingest (Emery-Dreifuss muscular dystrophy, 4 trials per page so pagination is
exercised). Parts of the PubMed XML the pipeline never reads (references, authors, MeSH,
copyright lines) are removed, and each abstract is cut to the NCT IDs it names.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qsl

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.conftest import CONDITION, CREDENTIALS, FIXTURES  # noqa: E402
from trialslink.__main__ import main  # noqa: E402
from trialslink.ids import find_ncts  # noqa: E402


def trim(body: bytes) -> bytes:
    """Drop what the pipeline never reads, and cut each abstract to the NCT IDs it names."""
    body = re.sub(
        rb"<(ReferenceList|AuthorList|MeshHeadingList|History|GrantList|ChemicalList|"
        rb"KeywordList|CopyrightInformation)\b.*?</\1>",
        b"",
        body,
        flags=re.S,
    )

    def cut(m: re.Match) -> bytes:
        return m[1] + " ".join(["[trimmed]", *find_ncts(m[2].decode())]).encode() + m[3]

    return re.sub(rb"(<AbstractText\b[^>]*>)(.*?)(</AbstractText>)", cut, body, flags=re.S)


class Recorder(httpx.HTTPTransport):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = super().handle_request(request)
        body = response.read()
        if b"<PubmedArticleSet" in body:
            body = trim(body)
        form = parse_qsl(request.content.decode()) if request.method == "POST" else []
        url = request.url.copy_remove_param("email").copy_remove_param("api_key")
        self.lines.append(
            json.dumps(
                {
                    "method": request.method,
                    "url": str(url),
                    "form": [(k, v) for k, v in form if k not in CREDENTIALS],
                    "status": response.status_code,
                    "body": body.decode(),
                }
            )
        )
        return httpx.Response(response.status_code, content=body)


if __name__ == "__main__":
    rec = Recorder()
    with tempfile.TemporaryDirectory() as tmp:
        code = main(["--data", tmp, "ingest", "--condition", CONDITION, "--page-size", "4"], rec)
    if code:
        sys.exit(code)
    (FIXTURES / "edmd.jsonl").write_text("\n".join(rec.lines) + "\n")
    print(f"recorded {len(rec.lines)} responses")
