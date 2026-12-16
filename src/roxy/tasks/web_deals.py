"""Free web search client and budget/deal-hunting tools (no extra paid API keys)."""

import html
import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")
_DDG_LINK_RE = re.compile(
    r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
    re.DOTALL | re.IGNORECASE,
)
_DDG_SNIPPET_RE = re.compile(
    r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>',
    re.DOTALL | re.IGNORECASE,
)


@dataclass(frozen=True)
class SearchResult:
    """Normalized web search result."""

    title: str
    url: str
    snippet: str


class SearchTransport(Protocol):
    """Protocol so unit tests can mock HTTP web search without hitting the network."""

    def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        ...


def _strip_html(raw: str) -> str:
    text = _TAG_RE.sub(" ", html.unescape(raw))
    return re.sub(r"\s+", " ", text).strip()


class DuckDuckGoWebSearch:
    """Zero-API-key DuckDuckGo search via instant answer + lightweight HTML fallback."""

    def __init__(self, *, timeout_seconds: float = 8.0) -> None:
        self.timeout_seconds = timeout_seconds

    def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        cleaned = query.strip()
        if not cleaned:
            return []

        results: list[SearchResult] = []
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ROXY/0.1"}

        # 1. Try lightweight HTML search results first for rich real links/deals
        try:
            with httpx.Client(timeout=self.timeout_seconds, follow_redirects=True) as client:
                resp = client.get(
                    "https://html.duckduckgo.com/html/",
                    params={"q": cleaned},
                    headers=headers,
                )
                if resp.status_code == 200:
                    links = _DDG_LINK_RE.findall(resp.text)
                    snippets = _DDG_SNIPPET_RE.findall(resp.text)
                    for idx, (url, raw_title) in enumerate(links[:max_results]):
                        title = _strip_html(raw_title)
                        snippet = _strip_html(snippets[idx]) if idx < len(snippets) else ""
                        if title:
                            results.append(SearchResult(title=title, url=url, snippet=snippet))
        except Exception as exc:  # noqa: BLE001
            logger.debug("DuckDuckGo HTML search failed: %s", exc)

        if results:
            return results[:max_results]

        # 2. Fallback to DuckDuckGo Instant Answer JSON API
        try:
            with httpx.Client(timeout=self.timeout_seconds, follow_redirects=True) as client:
                resp = client.get(
                    "https://api.duckduckgo.com/",
                    params={"q": cleaned, "format": "json", "no_html": "1", "skip_disambig": "1"},
                    headers=headers,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    abstract = str(data.get("AbstractText") or "").strip()
                    abstract_url = str(data.get("AbstractURL") or "").strip()
                    heading = str(data.get("Heading") or cleaned).strip()
                    if abstract:
                        results.append(
                            SearchResult(title=heading, url=abstract_url, snippet=abstract)
                        )
                    for topic in data.get("RelatedTopics") or []:
                        if len(results) >= max_results:
                            break
                        if isinstance(topic, dict) and topic.get("Text"):
                            results.append(
                                SearchResult(
                                    title=str(topic.get("Text"))[:80],
                                    url=str(topic.get("FirstURL") or ""),
                                    snippet=str(topic.get("Text")),
                                )
                            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("DuckDuckGo JSON search failed: %s", exc)

        return results[:max_results]


class WebSearchClient:
    """High-level web search wrapper with graceful timeout/offline error isolation."""

    def __init__(self, transport: SearchTransport | None = None) -> None:
        self.transport: SearchTransport = (
            transport if transport is not None else DuckDuckGoWebSearch()
        )

    def search(self, query: str, *, max_results: int = 5) -> list[SearchResult]:
        return self.transport.search(query, max_results=max_results)


_CATEGORY_QUERY_HINTS: dict[str, str] = {
    "food": "deals promo codes discounts",
    "marketplace": "Facebook Marketplace Kijiji used price",
    "auction": "eBay auction listing price",
    "tech": "best price deal discount",
    "gaming": "Steam Epic Games free deal IsThereAnyDeal",
    "streaming": "free legal streaming Tubi Pluto TV CBC Gem",
    "general": "best deal discount price",
}


class DealHunter:
    """Searches bargains, food promos, marketplaces, auctions, and legal freebies."""

    def __init__(self, search_client: WebSearchClient | None = None, *, default_region: str = "Waterloo Ontario") -> None:
        self.search_client = search_client if search_client is not None else WebSearchClient()
        self.default_region = default_region

    def build_deal_query(self, item_or_topic: str, *, category: str = "general", region: str | None = None) -> str:
        cat = category.strip().lower()
        hint = _CATEGORY_QUERY_HINTS.get(cat, _CATEGORY_QUERY_HINTS["general"])
        loc = region if region is not None else (self.default_region if cat in {"food", "marketplace"} else "")
        return " ".join(part for part in (item_or_topic.strip(), hint, loc) if part).strip()

    def search_deals(
        self,
        item_or_topic: str,
        *,
        category: str = "general",
        region: str | None = None,
        max_results: int = 5,
    ) -> tuple[str, list[SearchResult]]:
        query = self.build_deal_query(item_or_topic, category=category, region=region)
        results = self.search_client.search(query, max_results=max_results)
        return query, results


def compare_unit_prices(options: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare total cost and unit cost across multiple offers at 0 API cost.

    Each option dict supports: `name`, `price`, optional `shipping` (default 0),
    optional `quantity` (default 1.0).
    """
    if not options:
        raise ValueError("Provide at least one option to compare")

    ranked: list[dict[str, Any]] = []
    for opt in options:
        name = str(opt.get("name", "Option")).strip() or "Option"
        price = float(opt["price"])
        shipping = float(opt.get("shipping", 0.0))
        quantity = float(opt.get("quantity", 1.0))
        if price < 0 or shipping < 0 or quantity <= 0:
            raise ValueError(f"Invalid price/shipping/quantity for '{name}'")
        total_cost = round(price + shipping, 2)
        unit_cost = round(total_cost / quantity, 4)
        ranked.append(
            {
                "name": name,
                "total_cost": total_cost,
                "unit_cost": unit_cost,
                "quantity": quantity,
            }
        )

    ranked.sort(key=lambda x: (x["unit_cost"], x["total_cost"]))
    best = ranked[0]
    worst = ranked[-1]
    savings_per_unit = round(worst["unit_cost"] - best["unit_cost"], 4)
    return {
        "best_value": best,
        "ranked_options": ranked,
        "savings_per_unit_vs_worst": savings_per_unit,
    }
