"""Web tools: keyless search and readable page fetching.

* ``web_search`` uses DuckDuckGo's HTML endpoint (no key, best effort) or your
  own SearXNG instance (private and reliable; enable JSON output there).
* ``fetch_url`` downloads a page and turns it into compact readable text.
  Requests to loopback/private addresses are refused by default so a prompt
  injected into a web page cannot make Maria probe your local network.
"""

from __future__ import annotations

import asyncio
from html.parser import HTMLParser
import ipaddress
import re
import socket
from urllib.parse import parse_qs, quote_plus, unquote, urljoin, urlsplit

import httpx

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Maria/1.0 Safari/537.36"
MAX_DOWNLOAD = 3 * 1024 * 1024


class WebError(Exception):
    """A search or fetch failed; the message is safe to show the model and the user."""


class _DuckParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict] = []
        self._field: str | None = None
        self._current: dict | None = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "a" and "result__a" in classes:
            self._current = {"title": "", "url": attributes.get("href", ""), "snippet": ""}
            self.results.append(self._current)
            self._field = "title"
        elif "result__snippet" in classes and self._current is not None:
            self._field = "snippet"

    def handle_endtag(self, tag):
        if tag in {"a", "td", "div"}:
            self._field = None

    def handle_data(self, data):
        if self._field and self._current is not None:
            self._current[self._field] += data


def _clean_ddg_url(url: str) -> str:
    if url.startswith("//"):
        url = "https:" + url
    parts = urlsplit(url)
    if parts.netloc.endswith("duckduckgo.com") and parts.path.startswith("/l/"):
        target = parse_qs(parts.query).get("uddg", [""])[0]
        return unquote(target) or url
    return url


async def web_search(query: str, *, max_results: int = 6, engine: str = "duckduckgo", searxng_url: str = "",
                     client: httpx.AsyncClient | None = None) -> list[dict]:
    query = (query or "").strip()
    if not query:
        raise WebError("The search query is empty.")
    max_results = max(1, min(10, int(max_results)))
    owns = client is None
    client = client or httpx.AsyncClient(timeout=httpx.Timeout(15.0), headers={"User-Agent": USER_AGENT},
                                         follow_redirects=True)
    try:
        if engine == "searxng":
            if not searxng_url:
                raise WebError("Set your SearXNG address in Workshop → Tools.")
            response = await client.get(searxng_url.rstrip("/") + "/search", params={"q": query, "format": "json"})
            if response.status_code != 200:
                raise WebError(f"SearXNG answered {response.status_code}; is JSON output enabled?")
            items = response.json().get("results", [])
            return [{"title": i.get("title", "").strip(), "url": i.get("url", ""), "snippet": (i.get("content") or "").strip()}
                    for i in items[:max_results] if i.get("url")]
        response = await client.post("https://html.duckduckgo.com/html/", data={"q": query},
                                     headers={"Referer": "https://html.duckduckgo.com/"})
        if response.status_code != 200:
            raise WebError(f"DuckDuckGo answered {response.status_code}. Try again later or configure SearXNG.")
        parser = _DuckParser()
        parser.feed(response.text)
        results = []
        for item in parser.results:
            url = _clean_ddg_url(item["url"])
            if not url.startswith("http") or "duckduckgo.com/y.js" in url:
                continue
            results.append({"title": re.sub(r"\s+", " ", item["title"]).strip(), "url": url,
                            "snippet": re.sub(r"\s+", " ", item["snippet"]).strip()})
            if len(results) >= max_results:
                break
        if not results and "anomaly" in response.text.lower():
            raise WebError("DuckDuckGo is asking for a captcha; wait a little or configure SearXNG.")
        return results
    except httpx.HTTPError as exc:
        raise WebError(f"The search could not be completed ({exc.__class__.__name__}).") from exc
    except ValueError as exc:
        raise WebError("The search engine returned an unreadable response.") from exc
    finally:
        if owns:
            await client.aclose()


class _Readable(HTMLParser):
    """Strip a page down to headings, paragraphs, list items, code and links."""

    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "form", "aside", "iframe", "template",
            "button", "select"}
    BLOCK = {"p", "div", "section", "article", "main", "br", "tr", "table", "blockquote", "pre", "figure", "dd", "dt"}

    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.parts: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False
        self._link: str | None = None
        self.links: list[tuple[str, str]] = []
        self._link_text = ""

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
            return
        if tag == "title":
            self._in_title = True
        if self.skip:
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag == "code":
            self.parts.append("`")
        elif tag == "a":
            href = dict(attrs).get("href")
            if href and not href.startswith(("#", "javascript:", "mailto:")):
                self._link = urljoin(self.base, href)
                self._link_text = ""

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if tag == "title":
            self._in_title = False
        if self.skip:
            return
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"} or tag in self.BLOCK:
            self.parts.append("\n")
        elif tag == "code":
            self.parts.append("`")
        elif tag == "a" and self._link:
            text = self._link_text.strip()
            if text and len(self.links) < 40:
                self.links.append((text[:80], self._link))
            self._link = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self.skip:
            return
        self.parts.append(data)
        if self._link:
            self._link_text += data

    def text(self) -> str:
        raw = "".join(self.parts)
        raw = re.sub(r"[ \t\r\f\v]+", " ", raw)
        raw = re.sub(r" *\n *", "\n", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


async def _check_public(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise WebError("Only http(s) URLs can be fetched.")
    host = parts.hostname
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, parts.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebError(f"Could not resolve {host}.") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (address.is_private or address.is_loopback or address.is_link_local or address.is_reserved
                or address.is_multicast or address.is_unspecified):
            raise WebError(f"{host} points to a private or local address; fetching it is disabled "
                           "(Workshop → Privacy allows it).")


async def fetch_url(url: str, *, max_chars: int = 12000, allow_private: bool = False,
                    client: httpx.AsyncClient | None = None) -> dict:
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    owns = client is None
    client = client or httpx.AsyncClient(timeout=httpx.Timeout(20.0), headers={"User-Agent": USER_AGENT},
                                         follow_redirects=False)
    try:
        current = url
        for _ in range(6):
            if not allow_private:
                await _check_public(current)
            async with client.stream("GET", current, headers={"Accept": "text/html,text/plain,application/json;q=0.9,*/*;q=0.5"}) as response:
                if response.status_code in {301, 302, 303, 307, 308} and response.headers.get("location"):
                    current = urljoin(current, response.headers["location"])
                    continue
                if response.status_code >= 400:
                    raise WebError(f"The page answered HTTP {response.status_code}.")
                kind = response.headers.get("content-type", "").lower()
                body = bytearray()
                async for piece in response.aiter_bytes():
                    body.extend(piece)
                    if len(body) > MAX_DOWNLOAD:
                        break
                encoding = response.encoding or "utf-8"
                break
        else:
            raise WebError("Too many redirects.")
        text = bytes(body).decode(encoding, errors="replace")
        title = ""
        links: list[tuple[str, str]] = []
        if "html" in kind or text.lstrip().lower().startswith(("<!doctype html", "<html")):
            parser = _Readable(current)
            parser.feed(text)
            title, links, text = parser.title.strip(), parser.links, parser.text()
        elif not any(k in kind for k in ("text", "json", "xml", "javascript", "markdown")) and kind:
            raise WebError(f"That URL is not a readable page ({kind or 'unknown type'}).")
        truncated = len(text) > max_chars
        return {"url": current, "title": title[:200], "content": text[:max_chars], "truncated": truncated,
                "total_chars": len(text), "links": [{"text": t, "url": u} for t, u in links[:15]]}
    except httpx.HTTPError as exc:
        raise WebError(f"The page could not be fetched ({exc.__class__.__name__}).") from exc
    finally:
        if owns:
            await client.aclose()


def search_url(query: str) -> str:
    return "https://duckduckgo.com/?q=" + quote_plus(query)
