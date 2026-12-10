"""Pictures for presentations.

Three sources, in this order of preference for each slide:
* a picture the user attached to the conversation (by its file name);
* a picture URL the model found while researching;
* a search on Wikimedia Commons: no key, free licences, and an author and licence to credit.

Every download goes through the same guard as her web reading (http(s) only, no private or local addresses unless
the user allowed them, a size cap, checked redirects). Every picture is opened with Pillow before use, so a page or
a disguised file is refused, and it is shrunk to a sensible size and saved as PNG (with transparency) or JPEG.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import html
import io
import re
from urllib.parse import urljoin

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from maria import __version__
from maria.web import USER_AGENT, WebError, _check_public

MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 60_000_000
MAX_SIDE = 2000
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia asks automated clients to say who they are (a browser-like name is often refused from servers).
COMMONS_AGENT = f"Maria/{__version__} (local AI companion; https://github.com/KernelErlang/Maria) python-httpx"


@dataclass
class Picture:
    data: bytes
    ext: str                 # "png" or "jpg"
    width: int
    height: int
    credit: str = ""         # e.g. "Lighthouse at dusk: Ada Smith, CC BY-SA 4.0 (Wikimedia Commons)"
    source: str = ""         # the page to cite


def normalise(raw: bytes) -> tuple[bytes, str, int, int]:
    """Open, orient, shrink and re-encode a picture; refuse anything that is not one."""
    try:
        with Image.open(io.BytesIO(raw)) as image:
            width, height = image.size
            if width * height > MAX_PIXELS:
                raise WebError("That picture is far too large.")
            if width < 32 or height < 32:
                raise WebError("That picture is too small to use.")
            image.seek(0)
            image = ImageOps.exif_transpose(image)
            image.load()
            if max(image.size) > MAX_SIDE:
                image.thumbnail((MAX_SIDE, MAX_SIDE))
            alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
            out = io.BytesIO()
            if alpha:
                image.convert("RGBA").save(out, "PNG", optimize=True)
                ext = "png"
            else:
                image.convert("RGB").save(out, "JPEG", quality=86, optimize=True)
                ext = "jpg"
            return out.getvalue(), ext, image.size[0], image.size[1]
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise WebError("That is not a picture Maria can read.") from exc


async def download(url: str, *, client: httpx.AsyncClient, allow_private: bool = False,
                   agent: str | None = None) -> bytes:
    """Fetch the bytes of a picture, checking every redirect against the same rules as fetch_url."""
    current = (url or "").strip()
    if not re.match(r"^https?://", current, re.I):
        raise WebError("A picture's address must start with http:// or https://.")
    for _ in range(6):
        if not allow_private:
            await _check_public(current)
        headers = {"Accept": "image/*;q=0.9,*/*;q=0.1", **({"User-Agent": agent} if agent else {})}
        async with client.stream("GET", current, headers=headers) as response:
            if response.status_code in {301, 302, 303, 307, 308} and response.headers.get("location"):
                current = urljoin(current, response.headers["location"])
                continue
            if response.status_code >= 400:
                raise WebError(f"The picture's address answered HTTP {response.status_code}.")
            kind = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if kind and not (kind.startswith("image/") or kind == "application/octet-stream"):
                raise WebError(f"That address is not a picture ({kind}).")
            body = bytearray()
            async for piece in response.aiter_bytes():
                body.extend(piece)
                if len(body) > MAX_IMAGE_BYTES:
                    raise WebError("That picture is larger than 12 MB.")
            return bytes(body)
    raise WebError("Too many redirects.")


def _plain(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", markup or ""))).strip()


async def commons_search(query: str, *, client: httpx.AsyncClient, limit: int = 8) -> list[dict]:
    """Free-licensed pictures on Wikimedia Commons for a few plain words, best match first."""
    params = {"action": "query", "format": "json", "generator": "search", "gsrnamespace": "6",
              "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": str(limit), "prop": "imageinfo",
              "iiprop": "url|extmetadata|size|mime", "iiurlwidth": "1600"}
    try:
        response = await client.get(COMMONS_API, params=params,
                                    headers={"Accept": "application/json", "User-Agent": COMMONS_AGENT})
        response.raise_for_status()
        pages = (response.json().get("query") or {}).get("pages") or {}
    except httpx.HTTPStatusError as exc:
        raise WebError(f"Wikimedia Commons could not be searched just now (HTTP {exc.response.status_code}).") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise WebError(f"Wikimedia Commons could not be searched just now ({exc.__class__.__name__}).") from exc
    found = []
    for page in sorted(pages.values(), key=lambda p: p.get("index", 99)):
        info = (page.get("imageinfo") or [{}])[0]
        if info.get("mime") not in {"image/jpeg", "image/png", "image/webp", "image/gif", "image/tiff"}:
            continue
        if (info.get("width") or 0) < 500 or (info.get("height") or 0) < 300:
            continue
        meta = info.get("extmetadata") or {}
        name = re.sub(r"^File:|\.[A-Za-z0-9]{2,5}$", "", page.get("title", "")).replace("_", " ")
        artist = _plain((meta.get("Artist") or {}).get("value", "")) or "unknown author"
        licence = _plain((meta.get("LicenseShortName") or {}).get("value", "")) or "see source"
        found.append({"url": info.get("thumburl") or info.get("url"), "page": info.get("descriptionurl", ""),
                      "credit": f"{name[:80]}: {artist[:80]}, {licence[:40]} (Wikimedia Commons)"})
    return found


class PictureFinder:
    """Finds the picture for each slide. Failures never stop a deck: they are reported, and the slide adapts."""

    def __init__(self, *, allow_net: bool, allow_private: bool = False, attachments: dict[str, dict] | None = None,
                 client: httpx.AsyncClient | None = None, judge=None):
        self.allow_net = allow_net
        self.judge = judge                 # looks at the candidates and chooses (maria.office.judge), or None
        self.judgements: list[str] = []
        self._downloads = asyncio.Semaphore(4)  # at most four picture downloads at once, across all slides
        self.allow_private = allow_private
        self.attachments = {name.casefold(): item for name, item in (attachments or {}).items()}
        self.client = client
        self.problems: list[str] = []
        self._used: set[str] = set()       # one Commons picture is not repeated across slides

    async def __aenter__(self):
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=httpx.Timeout(20.0), follow_redirects=False,
                                            headers={"User-Agent": USER_AGENT})
            self._owns = True
        return self

    async def __aexit__(self, *exc):
        if getattr(self, "_owns", False):
            await self.client.aclose()

    async def find(self, *, attachment: str = "", url: str = "", query: str = "", context: str = "") -> Picture | None:
        if attachment:
            item = self.attachments.get(attachment.strip().casefold())
            if item is None:
                self.problems.append(f"No attached picture is called '{attachment}'.")
            else:
                try:
                    data, ext, w, h = await asyncio.to_thread(normalise, item["data"])
                    return Picture(data, ext, w, h, credit=f"{item['name']} (provided by you)")
                except WebError as exc:
                    self.problems.append(f"{item['name']}: {exc}")
        if not (url or query):
            return None
        if not self.allow_net:
            self.problems.append("Pictures from the web were skipped: this conversation is veiled (local only).")
            return None
        if url:
            try:
                async with self._downloads:
                    raw = await download(url, client=self.client, allow_private=self.allow_private)
                data, ext, w, h = await asyncio.to_thread(normalise, raw)
                return Picture(data, ext, w, h, credit=f"Picture: {url}", source=url)
            except (WebError, httpx.HTTPError) as exc:
                self.problems.append(f"{url}: {exc if isinstance(exc, WebError) else 'could not be downloaded'}")
        if query:
            try:
                candidates = await commons_search(query, client=self.client)
            except WebError as exc:
                self.problems.append(str(exc))
                return None
            wanted = 4 if self.judge else 1          # a judge chooses among a few; without one, the first will do
            waiting = [c for c in candidates[:8] if c["url"] and c["url"] not in self._used]
            pool: list[tuple[dict, Picture]] = []
            while waiting and len(pool) < wanted:  # fetched side by side, kept in search order
                batch, waiting = waiting[:wanted - len(pool)], waiting[wanted - len(pool):]
                pool += [got for got in await asyncio.gather(*(self._candidate(c) for c in batch)) if got]
            if not pool:
                self.problems.append(f"No usable free picture was found for '{query}'.")
                return None
            chosen = 0
            if self.judge is not None:
                try:
                    index, reason = await self.judge(context or query, [picture for _, picture in pool])
                except Exception as exc:          # a judge that fails never costs the slide its picture
                    self.problems.append(f"The pictures for '{query}' could not be judged ({exc}); the first was used.")
                else:
                    if index is None:
                        self.judgements.append(f"'{query}': none of {len(pool)} was good enough ({reason}).")
                        return None
                    chosen = index
                    self.judgements.append(f"'{query}': chose {index + 1} of {len(pool)}"
                                           + (f" ({reason})." if reason else "."))
            candidate, picture = pool[chosen]
            self._used.add(candidate["url"])
            return picture
        return None

    async def _candidate(self, candidate: dict) -> tuple[dict, Picture] | None:
        try:
            async with self._downloads:
                raw = await download(candidate["url"], client=self.client, allow_private=False, agent=COMMONS_AGENT)
            data, ext, w, h = await asyncio.to_thread(normalise, raw)
        except (WebError, httpx.HTTPError):
            return None
        return candidate, Picture(data, ext, w, h, credit=candidate["credit"], source=candidate["page"])

    async def find_all(self, requests: dict[int, dict]) -> dict[int, Picture]:
        """Pictures for several slides at once (a few at a time, in slide order for Commons de-duplication)."""
        found: dict[int, Picture] = {}
        gate = asyncio.Semaphore(3)

        async def one(index: int, request: dict) -> None:
            async with gate:
                picture = await self.find(**request)
                if picture is not None:
                    found[index] = picture

        await asyncio.gather(*(one(i, r) for i, r in sorted(requests.items())))
        return found
