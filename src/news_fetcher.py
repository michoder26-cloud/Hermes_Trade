"""
Real-time News Fetcher for XAU/USD Trading Bot
Fetches gold-relevant news from multiple RSS feeds
"""
import logging
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import List, Dict, Optional
import requests
import re

logger = logging.getLogger(__name__)

# Gold-relevant keywords for filtering
GOLD_KEYWORDS = [
    'gold', 'xau', 'precious metal', 'bullion',
    'fed', 'federal reserve', 'fomc', 'powell',
    'inflation', 'cpi', 'ppi', 'pce', 'nfp', 'nonfarm',
    'interest rate', 'rate hike', 'rate cut', 'monetary policy',
    'usd', 'dollar', 'dxy', 'treasury', 'yield',
    'geopolitical', 'war', 'crisis', 'sanction', 'iran', 'israel',
    'safe haven', 'risk aversion', 'risk appetite',
    'central bank', 'ecb', 'boe', 'boj', 'pboc',
    'recession', 'gdp', 'employment', 'jobless',
    'middle east', 'strait of hormuz', 'oil',
    'silver', 'commodity', 'metal',
]

# RSS Feed sources
RSS_FEEDS = [
    {
        "name": "FXStreet",
        "url": "https://www.fxstreet.com/rss",
        "timeout": 15,
    },
    {
        "name": "Investing.com Forex",
        "url": "https://www.investing.com/rss/news_1.rss",
        "timeout": 15,
    },
    {
        "name": "Investing.com Commodities",
        "url": "https://www.investing.com/rss/news_11.rss",
        "timeout": 15,
    },
    {
        "name": "Investing.com Economy",
        "url": "https://www.investing.com/rss/news_14.rss",
        "timeout": 15,
    },
    {
        "name": "ForexLive",
        "url": "https://www.forexlive.com/feed",
        "timeout": 15,
    },
]


def _is_gold_relevant(title: str, description: str = "") -> bool:
    """Check if news item is relevant to gold trading"""
    text = (title + " " + description).lower()
    for keyword in GOLD_KEYWORDS:
        if keyword in text:
            return True
    return False


def _parse_rss(xml_content: str, source_name: str, max_age_hours: int = 6) -> List[Dict]:
    """Parse RSS XML and extract relevant news items"""
    items = []
    cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)

    try:
        root = ET.fromstring(xml_content)
        # Handle namespaced RSS
        ns = {'dc': 'http://purl.org/dc/elements/1.1/'}

        for item in root.iter('item'):
            title = item.find('title')
            title_text = title.text if title is not None else ""

            desc = item.find('description')
            desc_text = desc.text if desc is not None else ""

            link = item.find('link')
            link_text = link.text if link is not None else ""

            pub_date = item.find('pubDate')
            pub_text = pub_date.text if pub_date is not None else ""

            # Parse date
            try:
                if pub_text:
                    # Try RFC 2822 format
                    from email.utils import parsedate_to_datetime
                    pub_dt = parsedate_to_datetime(pub_text)
                else:
                    continue
            except Exception:
                continue

            # Skip old news
            if pub_dt.replace(tzinfo=None) < cutoff:
                continue

            # Clean HTML from description
            desc_clean = re.sub(r'<[^>]+>', '', desc_text or "").strip()

            if _is_gold_relevant(title_text or "", desc_clean):
                items.append({
                    "title": (title_text or "").strip(),
                    "description": desc_clean[:300],
                    "link": link_text,
                    "published": pub_dt.isoformat(),
                    "source": source_name,
                })

    except ET.ParseError as e:
        logger.warning(f"Failed to parse RSS from {source_name}: {e}")

    return items


def fetch_news(max_items: int = 15, max_age_hours: int = 6) -> str:
    """
    Fetch gold-relevant news from all configured RSS feeds.
    Returns formatted news text for the AI analyst.
    """
    all_items = []

    for feed in RSS_FEEDS:
        try:
            resp = requests.get(
                feed["url"],
                timeout=feed["timeout"],
                headers={"User-Agent": "Mozilla/5.0 ClawTrade/1.0"}
            )
            if resp.status_code == 200:
                items = _parse_rss(resp.text, feed["name"], max_age_hours)
                all_items.extend(items)
                logger.info(f"📰 {feed['name']}: {len(items)} gold-relevant items")
            else:
                logger.warning(f"⚠️ {feed['name']} returned {resp.status_code}")
        except Exception as e:
            logger.warning(f"⚠️ Failed to fetch {feed['name']}: {e}")

    # Sort by most recent
    all_items.sort(key=lambda x: x["published"], reverse=True)

    # Limit
    all_items = all_items[:max_items]

    if not all_items:
        return "No recent gold-relevant news found."

    # Format for AI
    lines = ["📰 RECENT GOLD-RELEVANT NEWS (last 6 hours):", ""]
    for i, item in enumerate(all_items, 1):
        lines.append(f"{i}. [{item['source']}] {item['title']}")
        if item['description']:
            lines.append(f"   {item['description'][:200]}")
        lines.append(f"   Published: {item['published']}")
        lines.append("")

    return "\n".join(lines)


def fetch_news_structured(max_items: int = 15, max_age_hours: int = 6) -> List[Dict]:
    """Fetch news and return as structured list (for programmatic use)"""
    all_items = []

    for feed in RSS_FEEDS:
        try:
            resp = requests.get(
                feed["url"],
                timeout=feed["timeout"],
                headers={"User-Agent": "Mozilla/5.0 ClawTrade/1.0"}
            )
            if resp.status_code == 200:
                items = _parse_rss(resp.text, feed["name"], max_age_hours)
                all_items.extend(items)
        except Exception:
            pass

    all_items.sort(key=lambda x: x["published"], reverse=True)
    return all_items[:max_items]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    news = fetch_news()
    print(news)
    print(f"\nTotal items: {len(news.split(chr(10)))}")
