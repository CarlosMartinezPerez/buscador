import time
from typing import Dict, List
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS

from config import Config

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}


def _normalize_and_resolve_url(raw_url: str, timeout: int = 4) -> str:
    """Converte URLs relativas em absolutas e resolve redirecionamentos /go/v1/."""
    if not raw_url:
        return ""

    url = raw_url.strip()
    if url.startswith("/"):
        url = urljoin("https://duckduckgo.com", url)

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""

    if "/go/v1/" in parsed.path:
        try:
            resp = requests.get(
                url, headers=HEADERS, timeout=timeout, allow_redirects=True
            )
            if resp.url and resp.url.startswith(("http://", "https://")):
                return resp.url
        except Exception:
            return ""

    return url


def search_web_candidates(max_results_per_query: int = 8) -> List[Dict[str, str]]:
    """Pesquisa candidatos a editais na web e normaliza/resolve URLs."""
    ddgs = DDGS()
    candidates = []
    seen_urls = set()

    for query in Config.SEARCH_QUERIES:
        try:
            results = ddgs.text(query, max_results=max_results_per_query)
            for res in results:
                raw_url = res.get("href") or res.get("link")
                url = _normalize_and_resolve_url(raw_url)
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                candidates.append({
                    "title": res.get("title", ""),
                    "url": url,
                    "snippet": res.get("body", ""),
                })
        except Exception as e:
            print(f"[Searcher] Aviso ao buscar query '{query}': {e}", flush=True)
        time.sleep(1)

    return candidates


def fetch_page_content(url: str, timeout: int = 4, fallback_text: str = "") -> str:
    """Extrai texto da página ou usa fallback_text quando indisponível/PDF."""
    resolved_url = _normalize_and_resolve_url(url, timeout=timeout)
    if not resolved_url or resolved_url.lower().endswith(".pdf"):
        return fallback_text[:3000] if fallback_text else ""

    try:
        response = requests.get(
            resolved_url, headers=HEADERS, timeout=timeout, allow_redirects=True
        )
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "html.parser")
            for element in soup(
                ["script", "style", "nav", "footer", "header", "form", "svg"]
            ):
                element.extract()

            text = soup.get_text(separator=" ", strip=True)
            if text:
                return text[:3000]
    except Exception:
        pass

    return fallback_text[:3000] if fallback_text else ""