import socket
import gzip
from pathlib import Path

import httpx
import pytest

from api.schemas.collections import DocumentationSource
from api.services.collections.web import (
    IngestionError,
    WebIngestionPolicy,
    ingest_documentation_source,
    validate_public_url,
)


def public_resolver(_host: str, _port: int, **_kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]


def private_resolver(_host: str, _port: int, **_kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/docs/",
        "https://user:pass@example.com/docs/",
        "https://example.com:444/docs/",
    ],
)
def test_validate_public_url_rejects_unsafe_urls(url: str):
    with pytest.raises(IngestionError):
        validate_public_url(url, resolver=public_resolver)


def test_validate_public_url_rejects_private_resolution():
    with pytest.raises(IngestionError, match="public"):
        validate_public_url("https://example.com/docs/", resolver=private_resolver)


@pytest.mark.asyncio
async def test_llms_txt_discovers_markdown_and_preserves_source_url(tmp_path: Path):
    pages = {
        "https://example.com/llms.txt": httpx.Response(
            200,
            text="[Docs index](https://example.com/docs/llms.txt)",
            headers={"content-type": "text/plain"},
        ),
        "https://example.com/docs/llms.txt": httpx.Response(
            200,
            text="[Install](https://example.com/docs/install.md)",
            headers={"content-type": "text/plain"},
        ),
        "https://example.com/docs/install.md": httpx.Response(
            200,
            text="# Install\n\nRun the installer.",
            headers={"content-type": "text/markdown", "etag": '"v1"'},
        ),
    }

    async def handler(request: httpx.Request):
        return pages.get(str(request.url), httpx.Response(404))

    documents = await ingest_documentation_source(
        DocumentationSource(url="https://example.com/docs/"),
        tmp_path,
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )

    assert [doc.url for doc in documents] == ["https://example.com/docs/install.md"]
    assert documents[0].etag == '"v1"'
    snapshot = next(tmp_path.glob("*.md")).read_text(encoding="utf-8")
    assert "Source URL: https://example.com/docs/install.md" in snapshot
    assert "Run the installer" in snapshot


@pytest.mark.asyncio
async def test_html_fallback_is_same_origin_and_bounded(tmp_path: Path):
    async def handler(request: httpx.Request):
        url = str(request.url)
        if url.endswith(("/llms.txt", "/sitemap.xml")):
            return httpx.Response(404)
        if url == "https://example.com/docs/":
            return httpx.Response(
                200,
                text='<html><main><h1>Docs</h1><a href="/docs/a">A</a><a href="https://evil.example/x">X</a></main></html>',
                headers={"content-type": "text/html"},
            )
        if url == "https://example.com/docs/a":
            return httpx.Response(
                200,
                text="<main><h1>A</h1>Alpha</main>",
                headers={"content-type": "text/html"},
            )
        return httpx.Response(404)

    documents = await ingest_documentation_source(
        DocumentationSource(url="https://example.com/docs/", max_pages=2),
        tmp_path,
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )
    assert {doc.url for doc in documents} == {
        "https://example.com/docs/",
        "https://example.com/docs/a",
    }


@pytest.mark.asyncio
async def test_cross_origin_redirect_is_rejected(tmp_path: Path):
    async def handler(_request: httpx.Request):
        return httpx.Response(302, headers={"location": "https://evil.example/docs/"})

    with pytest.raises(IngestionError, match="redirect"):
        await ingest_documentation_source(
            DocumentationSource(url="https://example.com/docs/"),
            tmp_path,
            transport=httpx.MockTransport(handler),
            resolver=public_resolver,
        )


@pytest.mark.asyncio
async def test_response_size_limit_is_enforced(tmp_path: Path):
    async def handler(_request: httpx.Request):
        return httpx.Response(
            200, content=b"x" * 64, headers={"content-type": "text/plain"}
        )

    with pytest.raises(IngestionError, match="size limit"):
        await ingest_documentation_source(
            DocumentationSource(url="https://example.com/docs/"),
            tmp_path,
            policy=WebIngestionPolicy(max_response_bytes=32),
            transport=httpx.MockTransport(handler),
            resolver=public_resolver,
        )


@pytest.mark.asyncio
async def test_binary_document_is_converted_to_markdown_with_docling(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("DOCLING_SERVE_URL", "http://docling.local:5001")

    async def handler(request: httpx.Request):
        url = str(request.url)
        if url == "https://example.com/llms.txt":
            return httpx.Response(
                200,
                text="[Guide](https://example.com/docs/guide.pdf)",
                headers={"content-type": "text/plain"},
            )
        if url == "https://example.com/docs/guide.pdf":
            return httpx.Response(
                200,
                content=b"%PDF-1.7 example",
                headers={"content-type": "application/pdf"},
            )
        if url == "http://docling.local:5001/v1/convert/file":
            return httpx.Response(
                200,
                json={
                    "document": {
                        "filename": "guide.pdf",
                        "md_content": "# Converted guide\n\nStructured content.",
                    },
                    "status": "success",
                    "errors": [],
                    "processing_time": 0.1,
                },
            )
        return httpx.Response(404)

    documents = await ingest_documentation_source(
        DocumentationSource(url="https://example.com/docs/"),
        tmp_path,
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )

    assert documents[0].content == "# Converted guide\n\nStructured content."
    assert documents[0].content_type == "application/pdf"


@pytest.mark.asyncio
async def test_docling_documents_use_the_binary_response_limit(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DOCLING_SERVE_URL", "http://docling.local:5001")
    large_pdf = b"%PDF" + b"x" * (2 * 1024 * 1024)

    async def handler(request: httpx.Request):
        url = str(request.url)
        if url == "https://example.com/llms.txt":
            return httpx.Response(
                200,
                text="[Large guide](https://example.com/docs/large.pdf)",
                headers={"content-type": "text/plain"},
            )
        if url == "https://example.com/docs/large.pdf":
            return httpx.Response(
                200, content=large_pdf, headers={"content-type": "application/pdf"}
            )
        if url == "http://docling.local:5001/v1/convert/file":
            return httpx.Response(
                200,
                json={
                    "document": {"filename": "large.pdf", "md_content": "# Large guide"},
                    "status": "success",
                    "errors": [],
                    "processing_time": 0.1,
                },
            )
        return httpx.Response(404)

    try:
        documents = await ingest_documentation_source(
            DocumentationSource(url="https://example.com/docs/"),
            tmp_path,
            transport=httpx.MockTransport(handler),
            resolver=public_resolver,
        )
    except IngestionError as exc:
        pytest.fail(f"Docling document was rejected by the text response limit: {exc}")

    assert documents[0].content == "# Large guide"


@pytest.mark.asyncio
async def test_generic_markdown_is_not_sent_to_docling(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DOCLING_SERVE_URL", "http://docling.local:5001")
    docling_calls = 0

    async def handler(request: httpx.Request):
        nonlocal docling_calls
        url = str(request.url)
        if url == "https://example.com/llms.txt":
            return httpx.Response(200, text="[Guide](https://example.com/docs/guide.md)")
        if url == "https://example.com/docs/guide.md":
            return httpx.Response(200, content=b"# Plain Markdown")
        if url.startswith("http://docling.local:5001"):
            docling_calls += 1
        return httpx.Response(404)

    documents = await ingest_documentation_source(
        DocumentationSource(url="https://example.com/docs/"),
        tmp_path,
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )

    assert documents[0].content == "# Plain Markdown"
    assert docling_calls == 0


@pytest.mark.asyncio
async def test_unrelated_binary_is_not_sent_to_docling(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DOCLING_SERVE_URL", "http://docling.local:5001")
    docling_calls = 0

    async def handler(request: httpx.Request):
        nonlocal docling_calls
        url = str(request.url)
        if url == "https://example.com/llms.txt":
            return httpx.Response(200, text="[Archive](https://example.com/docs/files.zip)")
        if url == "https://example.com/docs/files.zip":
            return httpx.Response(
                200, content=b"PK\x03\x04archive", headers={"content-type": "application/zip"}
            )
        if url.startswith("http://docling.local:5001"):
            docling_calls += 1
        return httpx.Response(404)

    await ingest_documentation_source(
        DocumentationSource(url="https://example.com/docs/"),
        tmp_path,
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )

    assert docling_calls == 0


@pytest.mark.asyncio
async def test_content_length_is_rejected_before_streaming_body(tmp_path: Path):
    class ExplodingStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            raise AssertionError("oversized body must not be read")
            yield b""

    async def handler(_request: httpx.Request):
        return httpx.Response(
            200,
            headers={"content-type": "text/plain", "content-length": "1024"},
            stream=ExplodingStream(),
        )

    with pytest.raises(IngestionError, match="size limit"):
        await ingest_documentation_source(
            DocumentationSource(url="https://example.com/docs/"),
            tmp_path,
            policy=WebIngestionPolicy(max_response_bytes=32),
            transport=httpx.MockTransport(handler),
            resolver=public_resolver,
        )


@pytest.mark.asyncio
async def test_decoded_stream_does_not_reapply_content_encoding(tmp_path: Path):
    async def handler(request: httpx.Request):
        url = str(request.url)
        if url == "https://example.com/llms.txt":
            return httpx.Response(
                200,
                content=gzip.compress(b"[Guide](https://example.com/docs/guide.md)"),
                headers={"content-encoding": "gzip"},
            )
        if url == "https://example.com/docs/guide.md":
            return httpx.Response(
                200,
                content=gzip.compress(b"# Guide"),
                headers={"content-type": "text/markdown", "content-encoding": "gzip"},
            )
        return httpx.Response(404)

    documents = await ingest_documentation_source(
        DocumentationSource(url="https://example.com/docs/"),
        tmp_path,
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )

    assert documents[0].content == "# Guide"
