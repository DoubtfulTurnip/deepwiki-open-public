from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import socket
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree

import httpx
from bs4 import BeautifulSoup

from api.schemas.collections import DocumentationSource


class IngestionError(ValueError):
    """Raised when a documentation source violates the ingestion policy."""


@dataclass(frozen=True)
class WebIngestionPolicy:
    max_response_bytes: int = 2 * 1024 * 1024
    max_docling_response_bytes: int = 32 * 1024 * 1024
    max_total_bytes: int = 32 * 1024 * 1024
    request_timeout_seconds: float = 20.0
    max_redirects: int = 5


@dataclass(frozen=True)
class NormalizedDocument:
    url: str
    title: str
    content: str
    content_type: str
    etag: str | None = None
    last_modified: str | None = None

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.content.encode("utf-8")).hexdigest()


Resolver = Callable[..., Iterable[tuple]]


def _origin(url: str) -> tuple[str, str, int]:
    parsed = urlsplit(url)
    return parsed.scheme.lower(), (parsed.hostname or "").lower(), parsed.port or 443


def validate_public_url(url: str, *, resolver: Resolver = socket.getaddrinfo) -> str:
    """Validate and normalize an HTTPS URL before any network request."""

    parsed = urlsplit(url.strip())
    if parsed.scheme.lower() != "https":
        raise IngestionError("documentation URLs must use HTTPS")
    if not parsed.hostname or parsed.username or parsed.password:
        raise IngestionError("documentation URL contains invalid credentials or host")
    try:
        port = parsed.port
    except ValueError as exc:
        raise IngestionError("documentation URL has an invalid port") from exc
    if port not in (None, 443):
        raise IngestionError("documentation URLs may only use HTTPS port 443")

    try:
        addresses = list(resolver(parsed.hostname, 443, type=socket.SOCK_STREAM))
    except OSError as exc:
        raise IngestionError(
            f"could not resolve documentation host: {parsed.hostname}"
        ) from exc
    if not addresses:
        raise IngestionError(f"could not resolve documentation host: {parsed.hostname}")
    for result in addresses:
        address = result[4][0]
        try:
            parsed_address = ipaddress.ip_address(address)
        except ValueError as exc:
            raise IngestionError(
                "documentation host returned an invalid address"
            ) from exc
        if not parsed_address.is_global:
            raise IngestionError(
                "documentation hosts must resolve only to public addresses"
            )

    path = parsed.path or "/"
    return urlunsplit(("https", parsed.hostname.lower(), path, parsed.query, ""))


def _within_scope(url: str, origin: tuple[str, str, int], scope_path: str) -> bool:
    parsed = urlsplit(url)
    normalized_path = parsed.path or "/"
    return _origin(url) == origin and normalized_path.startswith(scope_path)


def _markdown_links(text: str, base_url: str) -> list[str]:
    links = re.findall(r"\[[^\]]*\]\(([^)\s]+)(?:\s+[^)]*)?\)", text)
    return [urljoin(base_url, link.strip("<>")) for link in links]


def _html_document(
    response: httpx.Response, url: str
) -> tuple[NormalizedDocument, list[str]]:
    soup = BeautifulSoup(response.text, "html.parser")
    for node in soup.select("script, style, noscript, nav, header, footer"):
        node.decompose()
    body = soup.find("main") or soup.find("article") or soup.body or soup
    title_node = body.find("h1") if body else None
    title = title_node.get_text(" ", strip=True) if title_node else ""
    if not title and soup.title:
        title = soup.title.get_text(" ", strip=True)
    title = (
        title or urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] or "Documentation"
    )
    links = [urljoin(url, item.get("href")) for item in body.find_all("a", href=True)]
    content = body.get_text("\n", strip=True)
    return (
        NormalizedDocument(
            url=url,
            title=title,
            content=f"# {title}\n\n{content}",
            content_type="text/html",
            etag=response.headers.get("etag"),
            last_modified=response.headers.get("last-modified"),
        ),
        links,
    )


def _text_document(response: httpx.Response, url: str) -> NormalizedDocument:
    title = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1] or "Documentation"
    return NormalizedDocument(
        url=url,
        title=title,
        content=response.text,
        content_type=response.headers.get("content-type", "text/plain").split(";", 1)[
            0
        ],
        etag=response.headers.get("etag"),
        last_modified=response.headers.get("last-modified"),
    )


def _is_text_document(content_type: str) -> bool:
    return (
        content_type.startswith("text/")
        or "json" in content_type
        or "xml" in content_type
        or "yaml" in content_type
    )


_DOCLING_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".ppt",
    ".pptx",
    ".xls",
    ".xlsx",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".bmp",
    ".webp",
}
_DOCLING_CONTENT_TYPES = {
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def _should_use_docling(content_type: str, url: str) -> bool:
    media_type = content_type.split(";", 1)[0].strip().lower()
    extension = Path(urlsplit(url).path).suffix.lower()
    return (
        media_type in _DOCLING_CONTENT_TYPES
        or media_type.startswith("image/")
        or extension in _DOCLING_EXTENSIONS
    )


def _is_html_document(response: httpx.Response) -> bool:
    content_type = response.headers.get("content-type", "").lower()
    prefix = response.content[:512].lstrip().lower()
    return "html" in content_type or prefix.startswith((b"<!doctype html", b"<html"))


async def _docling_document(
    response: httpx.Response,
    url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> NormalizedDocument | None:
    base_url = os.environ.get("DOCLING_SERVE_URL", "").strip().rstrip("/")
    if not base_url:
        return None
    filename = Path(urlsplit(url).path).name or "document"
    headers = {}
    api_key = os.environ.get("DOCLING_SERVE_API_KEY", "").strip()
    if api_key:
        headers["X-Api-Key"] = api_key
    try:
        async with httpx.AsyncClient(
            transport=transport,
            timeout=float(os.environ.get("DOCLING_SERVE_TIMEOUT", "180")),
            follow_redirects=False,
            trust_env=False,
            headers=headers,
        ) as client:
            converted = await client.post(
                f"{base_url}/v1/convert/file",
                files={
                    "files": (
                        filename,
                        response.content,
                        response.headers.get("content-type", "application/octet-stream"),
                    )
                },
                data={"to_formats": "md", "image_export_mode": "placeholder"},
            )
            converted.raise_for_status()
            payload = converted.json()
            markdown = payload.get("document", {}).get("md_content")
            if not markdown:
                raise IngestionError("Docling returned no Markdown content")
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        raise IngestionError(f"Docling conversion failed for {url}: {exc}") from exc
    return NormalizedDocument(
        url=url,
        title=Path(filename).stem or "Document",
        content=markdown,
        content_type=response.headers.get("content-type", "application/octet-stream").split(
            ";", 1
        )[0],
        etag=response.headers.get("etag"),
        last_modified=response.headers.get("last-modified"),
    )


def _snapshot_name(position: int, document: NormalizedDocument) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", document.title).strip("-").lower()[:64]
    slug = slug or "document"
    suffix = hashlib.sha256(document.url.encode("utf-8")).hexdigest()[:10]
    return f"{position:04d}-{slug}-{suffix}.md"


async def ingest_documentation_source(
    source: DocumentationSource,
    destination: Path,
    *,
    policy: WebIngestionPolicy | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    resolver: Resolver = socket.getaddrinfo,
) -> list[NormalizedDocument]:
    """Discover, fetch, normalize, and snapshot a documentation website."""

    policy = policy or WebIngestionPolicy()
    start_url = validate_public_url(source.url, resolver=resolver)
    source_origin = _origin(start_url)
    scope_path = urlsplit(start_url).path or "/"
    if not scope_path.endswith("/"):
        scope_path = scope_path.rsplit("/", 1)[0] + "/"
    total_bytes = 0

    async with httpx.AsyncClient(
        transport=transport,
        timeout=policy.request_timeout_seconds,
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": "DeepWiki-Documentation-Ingest/1.0"},
    ) as client:

        async def fetch(url: str) -> httpx.Response:
            nonlocal total_bytes
            current = validate_public_url(url, resolver=resolver)
            if _origin(current) != source_origin:
                raise IngestionError(
                    "cross-origin documentation request is not allowed"
                )
            for _ in range(policy.max_redirects + 1):
                request = client.build_request("GET", current)
                streamed = await client.send(request, stream=True)
                content_type = streamed.headers.get("content-type", "").lower()
                docling_limit_applies = (
                    source.use_docling
                    and bool(os.environ.get("DOCLING_SERVE_URL", "").strip())
                    and _should_use_docling(content_type, current)
                )
                response_limit = (
                    policy.max_docling_response_bytes
                    if docling_limit_applies
                    else policy.max_response_bytes
                )
                content_length = streamed.headers.get("content-length")
                try:
                    declared_length = int(content_length) if content_length else None
                except ValueError:
                    declared_length = None
                if declared_length is not None and declared_length > response_limit:
                    await streamed.aclose()
                    raise IngestionError("documentation response exceeded the size limit")
                chunks: list[bytes] = []
                response_bytes = 0
                try:
                    async for chunk in streamed.aiter_bytes():
                        response_bytes += len(chunk)
                        if response_bytes > response_limit:
                            raise IngestionError(
                                "documentation response exceeded the size limit"
                            )
                        if total_bytes + response_bytes > policy.max_total_bytes:
                            raise IngestionError(
                                "documentation ingestion exceeded the total size limit"
                            )
                        chunks.append(chunk)
                finally:
                    await streamed.aclose()
                body = b"".join(chunks)
                total_bytes += response_bytes
                response_headers = httpx.Headers(streamed.headers)
                response_headers.pop("content-encoding", None)
                response_headers.pop("content-length", None)
                response = httpx.Response(
                    streamed.status_code,
                    headers=response_headers,
                    content=body,
                    request=request,
                    extensions=streamed.extensions,
                )
                if response.status_code not in {301, 302, 303, 307, 308}:
                    return response
                location = response.headers.get("location")
                if not location:
                    raise IngestionError(
                        "documentation redirect did not include a location"
                    )
                redirected = validate_public_url(
                    urljoin(current, location), resolver=resolver
                )
                if _origin(redirected) != source_origin:
                    raise IngestionError("cross-origin redirect is not allowed")
                current = redirected
            raise IngestionError("documentation redirect limit exceeded")

        discovered: list[str] = []
        llms_queue = [urljoin(start_url, "/llms.txt")]
        seen_indexes: set[str] = set()
        while llms_queue:
            index_url = llms_queue.pop(0)
            if index_url in seen_indexes:
                continue
            seen_indexes.add(index_url)
            response = await fetch(index_url)
            if response.status_code == 404:
                continue
            response.raise_for_status()
            for link in _markdown_links(response.text, index_url):
                if not _within_scope(link, source_origin, scope_path):
                    continue
                clean_link = validate_public_url(link, resolver=resolver)
                name = urlsplit(clean_link).path.lower()
                if name.endswith("llms.txt"):
                    llms_queue.append(clean_link)
                elif clean_link not in discovered:
                    discovered.append(clean_link)

        if not discovered:
            sitemap = await fetch(urljoin(start_url, "/sitemap.xml"))
            if sitemap.status_code != 404:
                try:
                    root = ElementTree.fromstring(sitemap.content)
                    for loc in root.findall(".//{*}loc"):
                        if loc.text and _within_scope(
                            loc.text.strip(), source_origin, scope_path
                        ):
                            discovered.append(
                                validate_public_url(loc.text.strip(), resolver=resolver)
                            )
                except ElementTree.ParseError as exc:
                    raise IngestionError(
                        "documentation sitemap is not valid XML"
                    ) from exc

        documents: list[NormalizedDocument] = []
        if discovered:
            for url in discovered[: source.max_pages]:
                response = await fetch(url)
                if response.status_code == 404:
                    continue
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").lower()
                if _is_html_document(response):
                    document, _ = _html_document(response, url)
                elif source.use_docling and _should_use_docling(content_type, url):
                    document = await _docling_document(
                        response, url, transport=transport
                    ) or _text_document(response, url)
                else:
                    document = _text_document(response, url)
                documents.append(document)
        else:
            queue: list[tuple[str, int]] = [(start_url, 0)]
            seen: set[str] = set()
            while queue and len(documents) < source.max_pages:
                url, depth = queue.pop(0)
                if url in seen or not _within_scope(url, source_origin, scope_path):
                    continue
                seen.add(url)
                response = await fetch(url)
                if response.status_code == 404:
                    continue
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").lower()
                if _is_html_document(response):
                    document, links = _html_document(response, url)
                    if depth < source.max_depth:
                        for link in links:
                            if _within_scope(link, source_origin, scope_path):
                                clean_link = validate_public_url(
                                    link, resolver=resolver
                                )
                                if clean_link not in seen:
                                    queue.append((clean_link, depth + 1))
                elif source.use_docling and _should_use_docling(content_type, url):
                    document = await _docling_document(
                        response, url, transport=transport
                    ) or _text_document(response, url)
                else:
                    document = _text_document(response, url)
                documents.append(document)

    destination.mkdir(parents=True, exist_ok=True)
    for old_snapshot in destination.glob("*.md"):
        old_snapshot.unlink()
    for position, document in enumerate(documents, 1):
        metadata = [
            f"Source URL: {document.url}",
            f"Content Type: {document.content_type}",
            f"Content SHA256: {document.content_hash}",
        ]
        if document.etag:
            metadata.append(f"ETag: {document.etag}")
        if document.last_modified:
            metadata.append(f"Last-Modified: {document.last_modified}")
        snapshot = (
            "<!--\n"
            + "\n".join(metadata)
            + "\n-->\n\n"
            + document.content.strip()
            + "\n"
        )
        (destination / _snapshot_name(position, document)).write_text(
            snapshot, encoding="utf-8"
        )
    return documents
