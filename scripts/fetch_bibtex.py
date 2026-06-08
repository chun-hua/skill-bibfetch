#!/usr/bin/env python3
"""
BibTeX Fetcher — Multi-source academic citation retrieval with proxy support.

Search order: DBLP → Crossref → Semantic Scholar → Google Scholar
Publisher preference: ACM > Elsevier > Springer > IEEE > other > arXiv
Uses DOI content negotiation as the primary BibTeX source.

Two input modes:
  1. Plain title:      python fetch_bibtex.py "Paper Title Here"
  2. Citation parsing: python fetch_bibtex.py --parse "Author, A. (2024). Title. Venue."

  The --parse mode uses AI (DeepSeek) to decompose formatted citations into
  structured fields (title, authors, year), then builds an author-augmented
  search query for dramatically improved accuracy.

Usage:
    python fetch_bibtex.py "Paper Title Here"
    python fetch_bibtex.py --parse "Author (2024). Title. Venue."
    python fetch_bibtex.py --parse -f citations.txt
    python fetch_bibtex.py --parse --stdin < citations.txt
    python fetch_bibtex.py "Title 1" "Title 2" --output refs.bib

Proxy: auto-detected from HTTP_PROXY / HTTPS_PROXY / BIBTEX_PROXY env vars,
       falls back to http://127.0.0.1:7897 (override with --proxy)
AI key: auto-loaded from ~/.hermes/.env. OpenAI-compatible backend resolved from
        AI_API_KEY / DEEPSEEK_API_KEY / OPENAI_API_KEY, with AI_BASE_URL + AI_MODEL.

Configurable search:
  --stage-order   reorder stages    (env: BIBTEX_STAGE_ORDER)
  --skip-stages   skip stages       (env: BIBTEX_SKIP_STAGES, BIBTEX_SKIP_SCHOLAR=1)
  --stage-timeout per-request limit (env: BIBTEX_STAGE_TIMEOUT)
Optional keys: SEMANTIC_SCHOLAR_API_KEY (100 req/s), CROSSREF_MAILTO (polite pool).
"""

import os
import sys
import json
import time
import argparse
import re
import urllib.parse

# Force UTF-8 stdout/stderr so emoji status markers (✅ ⚠ ⏭) don't crash on
# legacy code-page consoles (e.g. Windows GBK/CP936). No-op where already UTF-8.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
from pathlib import Path

# ── Load .env file (for API keys when running outside Hermes) ──────────────
def _load_dotenv():
    """Load environment variables from Hermes .env file if present."""
    for dotenv_path in [
        Path.home() / ".hermes" / ".env",
        Path.home() / "AppData" / "Local" / "hermes" / ".env",
    ]:
        if dotenv_path.exists():
            with open(dotenv_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, _, val = line.partition("=")
                        key = key.strip()
                        val = val.strip().strip('"').strip("'")
                        if key and key not in os.environ:
                            os.environ[key] = val
            return

_load_dotenv()

# ── Proxy setup ────────────────────────────────────────────────────────────
def _setup_proxy():
    """Configure HTTP/HTTPS proxy. Respects env vars, defaults to 127.0.0.1:7897."""
    proxy = (
        os.environ.get("HTTPS_PROXY")
        or os.environ.get("HTTP_PROXY")
        or os.environ.get("BIBTEX_PROXY")
        or "http://127.0.0.1:7897"
    )
    os.environ.setdefault("HTTP_PROXY", proxy)
    os.environ.setdefault("HTTPS_PROXY", proxy)
    return proxy

PROXY = _setup_proxy()

# ── Per-request timeout (overridable via --stage-timeout / BIBTEX_STAGE_TIMEOUT) ──
def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except (TypeError, ValueError):
        return default

REQUEST_TIMEOUT = _env_int("BIBTEX_STAGE_TIMEOUT", 20)

# ── Search-stage registry ───────────────────────────────────────────────────
# Canonical stage names + accepted aliases (case-insensitive).
DEFAULT_STAGE_ORDER = ["dblp", "crossref", "semantic_scholar", "google_scholar"]
STAGE_ALIASES = {
    "dblp": "dblp",
    "crossref": "crossref", "cr": "crossref",
    "semantic_scholar": "semantic_scholar", "semanticscholar": "semantic_scholar",
    "semantic": "semantic_scholar", "s2": "semantic_scholar",
    "google_scholar": "google_scholar", "googlescholar": "google_scholar",
    "google": "google_scholar", "scholar": "google_scholar", "gs": "google_scholar",
}
STAGE_LABELS = {
    "dblp": "DBLP",
    "crossref": "Crossref API",
    "semantic_scholar": "Semantic Scholar",
    "google_scholar": "Google Scholar",
}

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# ── HTTP session with retry logic ──────────────────────────────────────────
def _make_session():
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=1.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "HEAD"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(
        {
            "User-Agent": "BibTeX-Fetcher/1.0 (mailto:researcher@example.com)",
        }
    )
    return session

SESSION = _make_session()

# ── AI citation decomposition ───────────────────────────────────────────────
def decompose_citation(raw_text: str, verbose: bool = True) -> dict:
    """
    Use LLM to decompose a raw citation string into structured fields.
    Input: any format — APA, MLA, plain title, author-year, etc.
    Returns: {title, authors, year, venue, error}
    """
    # OpenAI-compatible backend: works with DeepSeek, OpenAI, or any local/OpenAI-style
    # endpoint. Resolve key/endpoint/model from env, defaulting to DeepSeek.
    api_key = (
        os.environ.get("AI_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
    )
    base_url = (os.environ.get("AI_BASE_URL") or "https://api.deepseek.com/v1").rstrip("/")
    model = os.environ.get("AI_MODEL") or "deepseek-chat"
    endpoint = f"{base_url}/chat/completions"
    if not api_key:
        if verbose:
            print("  [AI Parse] No API key (set AI_API_KEY / DEEPSEEK_API_KEY / OPENAI_API_KEY) "
                  "— skipping decomposition", file=sys.stderr)
        return {"title": raw_text, "authors": "", "year": "", "venue": "", "error": "no_api_key"}

    prompt = f"""You are a citation parser. Given a raw academic citation string, extract the structured fields.

Return ONLY a valid JSON object with these keys:
- "title": the full paper title (string)
- "authors": comma-separated author names as "Last, First" or "First Last" (string, or empty if not found)
- "year": 4-digit publication year (string, or empty)
- "venue": journal/conference name (string, or empty)

Rules:
1. If the input is just a plain title (no authors/year), return it as title and leave others empty.
2. If the input is a formatted citation (e.g., "Author, A. (2024). Title. Venue."), extract all fields.
3. Never invent information — only extract what's explicitly present.
4. Strip trailing periods from titles.
5. Output ONLY the JSON object, no markdown, no explanation.

Input citation:
{raw_text}

JSON output:"""

    try:
        resp = SESSION.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
                "max_tokens": 500,
            },
            timeout=30,
        )
        if resp.status_code != 200:
            if verbose:
                print(f"  [AI Parse] API error {resp.status_code}: {resp.text[:200]}",
                      file=sys.stderr)
            return {"title": raw_text, "authors": "", "year": "", "venue": "",
                    "error": f"http_{resp.status_code}"}

        content = resp.json()["choices"][0]["message"]["content"].strip()
        # Strip markdown code fences if present
        if content.startswith("```"):
            content = re.sub(r"^```\w*\n?", "", content)
            content = re.sub(r"\n?```$", "", content)

        parsed = json.loads(content)
        result = {
            "title": parsed.get("title", raw_text).rstrip("."),
            "authors": parsed.get("authors", ""),
            "year": parsed.get("year", ""),
            "venue": parsed.get("venue", ""),
            "error": None,
        }
        if verbose:
            print(f"  [AI Parse] ✓ Title: {result['title'][:80]}")
            if result["authors"]:
                print(f"             Authors: {result['authors'][:80]}")
            if result["year"]:
                print(f"             Year: {result['year']}")
        return result
    except (json.JSONDecodeError, KeyError) as e:
        if verbose:
            print(f"  [AI Parse] Failed to parse LLM response: {e}", file=sys.stderr)
        return {"title": raw_text, "authors": "", "year": "", "venue": "", "error": str(e)}
    except requests.RequestException as e:
        if verbose:
            print(f"  [AI Parse] Request failed: {e}", file=sys.stderr)
        return {"title": raw_text, "authors": "", "year": "", "venue": "", "error": str(e)}


def _build_search_query(parsed: dict) -> str:
    """Build an optimized search query from parsed citation fields."""
    title = parsed.get("title", "")
    authors = parsed.get("authors", "")

    if not title:
        return ""

    # Extract first author's last name for improved search precision
    first_author_last = ""
    if authors:
        first_author = authors.split(",")[0].strip()
        # Handle "Last, First" format
        parts = first_author.split()
        if parts:
            first_author_last = parts[0].rstrip(",")

    if first_author_last and len(first_author_last) > 2:
        return f"{title} {first_author_last}"
    return title

# ── Publisher priority (higher = preferred) ───────────────────────────────
PUBLISHER_PRIORITY = {
    "association for computing machinery": 100,
    "acm": 100,
    "elsevier": 90,
    "springer": 80,
    "springer nature": 80,
    "ieee": 75,
    "institute of electrical and electronics engineers": 75,
    "oxford university press": 50,
    "cambridge university press": 50,
    "wiley": 50,
    "taylor & francis": 50,
    "sage": 50,
}
PUBLISHER_PRIORITY_DEFAULT = 30
ARXIV_PRIORITY = 10


def _publisher_score(item: dict) -> int:
    """Score a Crossref item by publisher preference."""
    publisher = (item.get("publisher") or "").strip().lower()
    container = ((item.get("container-title") or [""])[0] or "").strip().lower()

    # Published journal/conference > book-chapter > posted-content (arXiv)
    item_type = item.get("type", "")
    type_bonus = 0
    if item_type == "journal-article":
        type_bonus = 20
    elif item_type == "proceedings-article":
        type_bonus = 15
    elif item_type == "book-chapter":
        type_bonus = 5
    elif item_type == "posted-content":
        type_bonus = -10  # often arXiv preprints

    pub_score = PUBLISHER_PRIORITY_DEFAULT
    for key, score in PUBLISHER_PRIORITY.items():
        if key in publisher or key in container:
            pub_score = score
            break

    # Bonus for published venue
    if container and container != publisher:
        pub_score += 5

    return pub_score + type_bonus


def _is_published_bibtex(bibtex: str) -> bool:
    """Check if BibTeX entry represents a published work (not arXiv-only)."""
    bib_lower = bibtex.lower()

    # Use regex to match BibTeX field assignments (handles spaces around =)
    def _has_field(name: str) -> bool:
        return bool(re.search(rf"\b{name}\s*=\s*\{{", bib_lower))

    has_journal = _has_field("journal")
    has_booktitle = _has_field("booktitle")
    has_volume = _has_field("volume")
    has_pages = _has_field("pages")

    # ArXiv indicators
    has_archiveprefix = _has_field("archiveprefix")
    has_eprint = _has_field("eprint")
    is_arxiv_pub = "publisher" in bib_lower and re.search(
        r'publisher\s*=\s*\{arxiv', bib_lower
    )

    # Strong published signals
    if has_journal:
        return True
    if has_booktitle and (has_volume or has_pages):
        return True

    # Weaker signals — only if NOT clearly arXiv
    if is_arxiv_pub:
        return False
    if has_archiveprefix or has_eprint:
        return False
    if has_booktitle:
        return True

    return False


# ── Crossref search ────────────────────────────────────────────────────────
def search_crossref(title: str, max_results: int = 10) -> list[dict]:
    """Search Crossref API for papers matching the title."""
    url = "https://api.crossref.org/works"
    params = {
        "query": title,
        "rows": min(max_results, 50),
        "sort": "relevance",
    }
    # Polite-pool access (50 req/s) when an email is registered via CROSSREF_MAILTO.
    mailto = os.environ.get("CROSSREF_MAILTO")
    if mailto:
        params["mailto"] = mailto
    try:
        r = SESSION.get(url, params=params, timeout=REQUEST_TIMEOUT)
        if r.status_code == 200:
            items = r.json().get("message", {}).get("items", [])
            return items
        print(f"  [Crossref] HTTP {r.status_code}", file=sys.stderr)
    except requests.RequestException as e:
        print(f"  [Crossref] Error: {e}", file=sys.stderr)
    return []


# ── DOI → BibTeX via content negotiation ───────────────────────────────────
def fetch_bibtex_by_doi(doi: str) -> str | None:
    """Get BibTeX entry via DOI content negotiation."""
    url = f"https://doi.org/{doi}"
    headers = {"Accept": "application/x-bibtex; charset=utf-8"}
    try:
        r = SESSION.get(url, headers=headers, allow_redirects=True, timeout=REQUEST_TIMEOUT)
        if r.status_code == 200 and r.text.strip():
            return r.text.strip()
        print(f"  [DOI:{doi}] HTTP {r.status_code}", file=sys.stderr)
    except requests.RequestException as e:
        print(f"  [DOI:{doi}] Error: {e}", file=sys.stderr)
    return None


# ── Title similarity ───────────────────────────────────────────────────────
def _title_similarity(query: str, candidate: str) -> float:
    """Compute Jaccard similarity between query and candidate title (0-1).
    Uses Jaccard to penalize candidates with many extra words."""
    if not candidate:
        return 0.0
    # Normalize: lowercase, split on non-alpha
    def _tokenize(s: str) -> set[str]:
        import re
        words = re.findall(r'[a-z0-9]+', s.lower())
        # Filter stopwords for better matching
        stopwords = {'a', 'an', 'the', 'is', 'are', 'of', 'for', 'in', 'on', 'to', 'and', 'or', 'but', 'not', 'with', 'by', 'at', 'from'}
        return {w for w in words if w not in stopwords and len(w) > 1}

    q_tokens = _tokenize(query)
    c_tokens = _tokenize(candidate)

    if not q_tokens:
        return 0.0

    intersection = q_tokens & c_tokens
    union = q_tokens | c_tokens
    return len(intersection) / len(union) if union else 0.0


# ── DBLP search ────────────────────────────────────────────────────────────
def search_dblp(title: str, max_results: int = 8) -> list[dict]:
    """Search DBLP for papers. Returns list of {doi, venue, year, title, authors, type, url}."""
    url = "https://dblp.org/search/publ/api"
    params = {
        "q": title,
        "format": "json",
        "h": min(max_results, 30),
    }
    try:
        r = SESSION.get(url, params=params, timeout=REQUEST_TIMEOUT)
        if r.status_code == 200:
            hits = r.json().get("result", {}).get("hits", {}).get("hit", [])
            results = []
            for h in hits:
                info = h.get("info", {})
                # Parse authors
                author_list = info.get("authors", {}).get("author", [])
                if isinstance(author_list, dict):
                    author_list = [author_list]
                authors = " and ".join(
                    a.get("text", "") for a in author_list if a.get("text")
                )
                # Title similarity filter
                candidate_title = info.get("title", "")
                sim = _title_similarity(title, candidate_title)
                results.append(
                    {
                        "title": candidate_title,
                        "doi": info.get("doi"),
                        "venue": info.get("venue", ""),
                        "year": info.get("year", ""),
                        "type": info.get("type", ""),
                        "authors": authors,
                        "url": info.get("url", ""),
                        "source": "dblp",
                        "similarity": sim,
                    }
                )
            # Sort by similarity (high to low)
            results.sort(key=lambda x: x["similarity"], reverse=True)
            return results
        print(f"  [DBLP] HTTP {r.status_code}", file=sys.stderr)
    except requests.RequestException as e:
        print(f"  [DBLP] Error: {e}", file=sys.stderr)
    return []


# ── Semantic Scholar search ─────────────────────────────────────────────────
def search_semantic_scholar(title: str, max_results: int = 5) -> list[dict]:
    """Search Semantic Scholar API. Returns list with externalIds, venue, etc."""
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": title,
        "limit": min(max_results, 10),
        "fields": "title,externalIds,publicationVenue,year,publicationTypes",
    }
    # Authenticated requests get 100 req/s (vs 1 req/s anonymous).
    s2_key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY")
    headers = {"x-api-key": s2_key} if s2_key else {}
    try:
        r = SESSION.get(url, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
        if r.status_code == 200:
            data = r.json().get("data", [])
            results = []
            for p in data:
                ext_ids = p.get("externalIds", {}) or {}
                venue = p.get("publicationVenue") or {}
                results.append(
                    {
                        "title": p.get("title", ""),
                        "doi": ext_ids.get("DOI"),
                        "arxiv_id": ext_ids.get("ArXiv"),
                        "venue": venue.get("name", "") if venue else "",
                        "year": p.get("year"),
                        "pub_types": p.get("publicationTypes", []),
                        "source": "semantic_scholar",
                    }
                )
            return results
        elif r.status_code == 429:
            print(f"  [SemanticScholar] Rate limited, waiting 5s...", file=sys.stderr)
            time.sleep(5)
            return search_semantic_scholar(title, max_results)
        else:
            print(f"  [SemanticScholar] HTTP {r.status_code}", file=sys.stderr)
    except requests.RequestException as e:
        print(f"  [SemanticScholar] Error: {e}", file=sys.stderr)
    return []


# ── Google Scholar (via scholarly) ─────────────────────────────────────────
def search_google_scholar(title: str, max_results: int = 3) -> list[dict]:
    """Search Google Scholar via scholarly library."""
    try:
        from scholarly import scholarly

        # Configure proxy for scholarly
        scholarly_proxy = {"http": PROXY, "https": PROXY}
        if hasattr(scholarly, "use_proxy"):
            scholarly.use_proxy(scholarly_proxy)

        results = []
        search_query = scholarly.search_pubs(title)
        for i, pub in enumerate(search_query):
            if i >= max_results:
                break
            try:
                bib = scholarly.bibtex(pub)
                bib_dict = pub.get("bib", {})
                results.append(
                    {
                        "title": bib_dict.get("title", ""),
                        "bibtex": bib,
                        "venue": bib_dict.get("venue", "") or bib_dict.get("journal", ""),
                        "year": bib_dict.get("pub_year", ""),
                        "source": "google_scholar",
                    }
                )
            except Exception:
                continue
        return results
    except ImportError:
        print(f"  [Scholar] scholarly library not installed", file=sys.stderr)
        return []
    except Exception as e:
        print(f"  [Scholar] Error: {e}", file=sys.stderr)
        return []


# ── DBLP → BibTeX constructor (for papers without DOI) ────────────────────
def _dblp_to_bibtex(dblp_result: dict) -> str:
    """Construct BibTeX from DBLP metadata when no DOI is available."""
    title = dblp_result.get("title", "Unknown Title")
    authors = dblp_result.get("authors", "")
    year = dblp_result.get("year", "")
    venue = dblp_result.get("venue", "")
    pub_type = dblp_result.get("type", "")
    url = dblp_result.get("url", "")

    # Generate citation key: FirstAuthorLastNameYear_FirstWord
    if authors:
        first_author_last = authors.split("and")[0].strip().split()[-1].replace(" ", "")
    else:
        first_author_last = "Unknown"
    first_word = title.split()[0].replace("-", "").replace(":", "").replace(",", "")
    citation_key = f"{first_author_last}{year}_{first_word}"

    # Determine entry type
    if pub_type.lower() in ("conference and workshop papers", "informal publications"):
        entry_type = "inproceedings"
        venue_field = "booktitle"
    elif pub_type.lower() in ("journal articles",):
        entry_type = "article"
        venue_field = "journal"
    else:
        # Heuristic: check venue name
        is_conf = any(
            kw in venue.lower()
            for kw in ["conference", "proc", "workshop", "symposium", "nips", "icml", "cvpr"]
        )
        if is_conf:
            entry_type = "inproceedings"
            venue_field = "booktitle"
        else:
            entry_type = "article"
            venue_field = "journal"

    bib_lines = [f"@{entry_type}{{{citation_key},"]
    bib_lines.append(f"  title     = {{{title}}},")
    if authors:
        bib_lines.append(f"  author    = {{{authors}}},")
    if year:
        bib_lines.append(f"  year      = {{{year}}},")
    if venue:
        bib_lines.append(f"  {venue_field} = {{{venue}}},")
    if url:
        bib_lines.append(f"  url       = {{{url}}},")
    bib_lines.append("}")

    return "\n".join(bib_lines)
# ── Per-stage search functions ─────────────────────────────────────────────
# Each stage mutates `result` in place. Returns True if the cascade should STOP
# (a published entry was found); arXiv/preprint hits are kept as a fallback only.
SIMILARITY_THRESHOLD = 0.50  # Min Jaccard to accept a DBLP match
RE_SEARCH_THRESHOLD = 0.70   # If ALL DBLP matches below this, title is too generic


def _stage_dblp(title: str, result: dict, verbose: bool = True) -> bool:
    dblp_results = search_dblp(title)
    if dblp_results:
        for dr in dblp_results:
            sim = dr.get("similarity", 0)
            doi = dr.get("doi")
            venue = dr.get("venue", "")
            year = dr.get("year", "")
            dblp_title = dr.get("title", "")

            if sim < SIMILARITY_THRESHOLD:
                if verbose and sim > 0:
                    print(f"    ⏭  Similarity {sim:.2f} < {SIMILARITY_THRESHOLD}: {dblp_title[:60]}")
                continue

            if verbose:
                print(f"    [{sim:.2f}] {dblp_title[:80]}")
                print(f"    Venue: {venue} | Year: {year} | DOI: {doi or '(none)'}")

            # If DBLP has DOI, try content negotiation
            if doi:
                bibtex = fetch_bibtex_by_doi(doi)
                if bibtex:
                    published = _is_published_bibtex(bibtex)
                    if published:
                        result["bibtex"] = bibtex
                        result["source"] = f"dblp+doi:{doi}"
                        result["published"] = True
                        if verbose:
                            print(f"  ✅ Found published BibTeX via DBLP DOI")
                        return True
                    # Keep arXiv/preprint as fallback
                    if result["bibtex"] is None:
                        result["bibtex"] = bibtex
                        result["source"] = f"dblp+doi:{doi}"
                        result["published"] = False

            # If no DOI but DBLP has venue info → construct BibTeX from metadata
            if result["bibtex"] is None and venue:
                bibtex = _dblp_to_bibtex(dr)
                result["bibtex"] = bibtex
                result["source"] = f"dblp:venue={venue}"
                result["published"] = True
                if verbose:
                    print(f"  ✅ Constructed BibTeX from DBLP metadata")
                return True

        # If ALL DBLP results are below the re-search threshold, the title is too
        # generic/common for DBLP ranking — fall through to the next source.
        best_sim = dblp_results[0].get("similarity", 0)
        if best_sim < RE_SEARCH_THRESHOLD and best_sim > 0 and verbose:
            print(f"    ⚠ Best DBLP match only {best_sim:.2f} — title too generic, "
                  f"trying next source...")
    return False


def _stage_crossref(title: str, result: dict, verbose: bool = True) -> bool:
    crossref_items = search_crossref(title)
    if crossref_items:
        scored = [(it, _publisher_score(it)) for it in crossref_items]
        scored.sort(key=lambda x: x[1], reverse=True)

        for item, score in scored:
            doi = item.get("DOI")
            if not doi:
                continue

            bibtex = fetch_bibtex_by_doi(doi)
            if not bibtex:
                continue

            published = _is_published_bibtex(bibtex)
            publisher = item.get("publisher", "?")
            container = (item.get("container-title") or ["?"])[0]

            if verbose:
                status = "✓ PUBLISHED" if published else "⚠ arXiv/preprint"
                print(f"    {status} DOI:{doi} score={score}")
                print(f"    Publisher: {publisher}")
                print(f"    Venue: {container}")

            if published:
                result["bibtex"] = bibtex
                result["source"] = f"crossref+doi:{doi}"
                result["published"] = True
                if verbose:
                    print(f"  ✅ Found published BibTeX via Crossref")
                return True

            if result["bibtex"] is None:
                result["bibtex"] = bibtex
                result["source"] = f"crossref+doi:{doi} (arXiv preprint)"
                result["published"] = False
    return False


def _stage_semantic_scholar(title: str, result: dict, verbose: bool = True) -> bool:
    for sr in search_semantic_scholar(title):
        doi = sr.get("doi")
        if not doi:
            continue

        bibtex = fetch_bibtex_by_doi(doi)
        if not bibtex:
            continue

        published = _is_published_bibtex(bibtex)
        if published:
            result["bibtex"] = bibtex
            result["source"] = f"semantic_scholar+doi:{doi}"
            result["published"] = True
            if verbose:
                print(f"  ✅ Found published BibTeX via Semantic Scholar")
            return True

        if result["bibtex"] is None:
            result["bibtex"] = bibtex
            result["source"] = f"semantic_scholar+doi:{doi}"
    return False


def _stage_google_scholar(title: str, result: dict, verbose: bool = True) -> bool:
    for sr in search_google_scholar(title):
        bibtex = sr.get("bibtex")
        if bibtex:
            published = _is_published_bibtex(bibtex)
            result["bibtex"] = bibtex
            result["source"] = "google_scholar"
            result["published"] = published
            if verbose:
                status = "published" if published else "preprint"
                print(f"  ✅ Found BibTeX via Google Scholar ({status})")
            return True
    return False


STAGE_FUNCS = {
    "dblp": _stage_dblp,
    "crossref": _stage_crossref,
    "semantic_scholar": _stage_semantic_scholar,
    "google_scholar": _stage_google_scholar,
}


def fetch_bibtex_for_paper(
    title: str,
    verbose: bool = True,
    stage_order: list[str] | None = None,
    skip_stages: set[str] | None = None,
) -> dict:
    """
    Fetch BibTeX for a single paper title by running the configured search cascade.

    Default order: DBLP → Crossref → Semantic Scholar → Google Scholar.
    Each stage stops the cascade as soon as it finds a *published* entry; arXiv /
    preprint hits are kept as a fallback only when no published entry is found.

    Args:
        stage_order: ordered list of stage names to run (defaults to DEFAULT_STAGE_ORDER).
        skip_stages: set of stage names to skip entirely.

    Returns {"title", "bibtex", "source", "published", "error"}.
    """
    stage_order = stage_order or DEFAULT_STAGE_ORDER
    skip_stages = skip_stages or set()
    active = [s for s in stage_order if s in STAGE_FUNCS and s not in skip_stages]

    result = {
        "title": title,
        "bibtex": None,
        "source": None,
        "published": False,
        "error": None,
    }

    if verbose:
        print(f"\n{'='*70}")
        print(f"Searching: {title}")
        print(f"Cascade: {' → '.join(STAGE_LABELS[s] for s in active) or '(none)'}")
        print(f"{'='*70}")

    for i, stage in enumerate(active, 1):
        if verbose:
            print(f"  [{i}/{len(active)}] {STAGE_LABELS[stage]}...")
        if STAGE_FUNCS[stage](title, result, verbose):
            return result

    # ── No published result from any stage ──────────────────────────────────
    if result["bibtex"]:
        if verbose:
            print(f"  ⚠ Only arXiv/preprint version found")
        return result

    result["error"] = "No BibTeX found from any source"
    if verbose:
        print(f"  ❌ {result['error']}")
    return result


# ── Stage configuration resolver ────────────────────────────────────────────
def _resolve_stages(cli_order: str | None, cli_skip: str | None) -> tuple[list[str], set[str]]:
    """Resolve search order + skip set from CLI args and env vars.

    Order priority:   --stage-order  >  BIBTEX_STAGE_ORDER  >  default
    Skip is the UNION of:  --skip-stages, BIBTEX_SKIP_STAGES, BIBTEX_SKIP_SCHOLAR=1
    Stage names are case-insensitive and accept aliases (see STAGE_ALIASES).
    """
    def _parse(raw: str | None) -> list[str]:
        if not raw:
            return []
        out = []
        for tok in re.split(r"[,\s]+", raw.strip()):
            mapped = STAGE_ALIASES.get(tok.lower())
            if mapped and mapped not in out:
                out.append(mapped)
        return out

    order = _parse(cli_order or os.environ.get("BIBTEX_STAGE_ORDER")) or list(DEFAULT_STAGE_ORDER)

    skip = set(_parse(cli_skip or os.environ.get("BIBTEX_SKIP_STAGES")))
    if os.environ.get("BIBTEX_SKIP_SCHOLAR"):
        skip.add("google_scholar")

    return order, skip


# ── Post-processing: clean BibTeX ──────────────────────────────────────────
def clean_bibtex(bibtex: str, citation_key: str | None = None) -> str:
    """Clean and optionally re-key a BibTeX entry."""
    bibtex = bibtex.strip()
    # Normalize unicode
    bibtex = bibtex.replace("â€“", "--")
    bibtex = bibtex.replace("â€”", "---")
    bibtex = bibtex.replace("â€™", "'")
    bibtex = bibtex.replace("â€œ", '"')
    bibtex = bibtex.replace('â€', '"')

    # Replace citation key if requested
    if citation_key:
        # Match @type{KEY,
        bibtex = re.sub(r"(@\w+\{)[^,]+", rf"\1{citation_key}", bibtex, count=1)

    return bibtex + "\n"


# ── Main entry point ────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="BibTeX Fetcher — Retrieve BibTeX citations for academic papers",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python fetch_bibtex.py "Attention Is All You Need"
  python fetch_bibtex.py -f papers.txt -o references.bib
  echo "Paper Title" | python fetch_bibtex.py --stdin
  python fetch_bibtex.py "Title 1" "Title 2" --no-arxiv
  python fetch_bibtex.py "Title" --stage-order crossref,dblp
  python fetch_bibtex.py -f papers.txt --skip-stages google_scholar
  python fetch_bibtex.py "Title" --stage-timeout 40
        """,
    )
    parser.add_argument(
        "titles",
        nargs="*",
        help="Paper titles to search for (quote if multi-word)",
    )
    parser.add_argument(
        "-f", "--file",
        help="Read paper titles from file (one per line)",
    )
    parser.add_argument(
        "--stdin",
        action="store_true",
        help="Read paper titles from stdin (one per line)",
    )
    parser.add_argument(
        "-o", "--output",
        default=None,
        help="Output BibTeX file (default: print to stdout)",
    )
    parser.add_argument(
        "--no-arxiv",
        action="store_true",
        help="Skip arXiv-only results; only return published versions",
    )
    parser.add_argument(
        "--parse",
        action="store_true",
        help="AI-decompose each input as a citation string (extract title, authors, year before searching)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        default=True,
        help="Verbose progress output (default)",
    )
    parser.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="Quiet mode — only print BibTeX",
    )
    parser.add_argument(
        "--proxy",
        default=None,
        help="Override proxy (default: from env or http://127.0.0.1:7897)",
    )
    parser.add_argument(
        "--stage-order",
        default=None,
        metavar="STAGES",
        help="Comma/space-separated search order, e.g. 'crossref,dblp,semantic_scholar'. "
             "Overrides BIBTEX_STAGE_ORDER. Default: dblp,crossref,semantic_scholar,google_scholar",
    )
    parser.add_argument(
        "--skip-stages",
        default=None,
        metavar="STAGES",
        help="Comma/space-separated stages to skip, e.g. 'google_scholar'. "
             "Merged with BIBTEX_SKIP_STAGES and BIBTEX_SKIP_SCHOLAR.",
    )
    parser.add_argument(
        "--stage-timeout",
        type=int,
        default=None,
        metavar="SECONDS",
        help="Per-request timeout in seconds (default: 20, or BIBTEX_STAGE_TIMEOUT).",
    )

    args = parser.parse_args()

    # Configure proxy
    global PROXY, SESSION, REQUEST_TIMEOUT
    if args.proxy:
        PROXY = args.proxy
        os.environ["HTTP_PROXY"] = PROXY
        os.environ["HTTPS_PROXY"] = PROXY
        SESSION = _make_session()

    if args.stage_timeout:
        REQUEST_TIMEOUT = args.stage_timeout

    # Resolve search-stage order + skip set from CLI args and env vars
    stage_order, skip_stages = _resolve_stages(args.stage_order, args.skip_stages)

    verbose = not args.quiet

    # Collect titles
    titles = list(args.titles)

    if args.stdin:
        titles.extend(line.strip() for line in sys.stdin if line.strip())

    if args.file:
        with open(args.file, "r", encoding="utf-8") as f:
            titles.extend(line.strip() for line in f if line.strip())

    if not titles:
        parser.print_help()
        print("\nError: No paper titles provided.", file=sys.stderr)
        sys.exit(1)

    if verbose:
        print(f"BibTeX Fetcher — {len(titles)} paper(s)")
        print(f"Proxy: {PROXY}  |  Timeout: {REQUEST_TIMEOUT}s")
        print(f"Search order: {' → '.join(STAGE_LABELS[s] for s in stage_order if s not in skip_stages)}")
        if skip_stages:
            print(f"Skipped stages: {', '.join(sorted(skip_stages))}")
        print(f"ArXiv filter: {'exclude' if args.no_arxiv else 'include'}")

    # Process each title
    all_bibtex = []
    success_count = 0
    arxiv_count = 0
    fail_count = 0

    for title in titles:
        # ── AI pre-processing: decompose citation if --parse is set ──────
        search_query = title
        parsed_meta = None
        if args.parse:
            if verbose:
                print(f"\n{'─'*70}")
                print(f"Input: {title[:120]}")
            parsed_meta = decompose_citation(title, verbose=verbose)
            search_query = _build_search_query(parsed_meta)
            if verbose and search_query != title:
                print(f"  [AI Parse] Search query: {search_query[:120]}")

        result = fetch_bibtex_for_paper(
            search_query, verbose=verbose,
            stage_order=stage_order, skip_stages=skip_stages,
        )

        if result["bibtex"]:
            if not result["published"] and args.no_arxiv:
                if verbose:
                    print(f"  ⏭  Skipping arXiv-only result (--no-arxiv)")
                arxiv_count += 1
                continue

            bibtex = clean_bibtex(result["bibtex"])
            # Add source comment
            bibtex = f"% Source: {result['source']}\n{bibtex}"
            all_bibtex.append(bibtex)

            if result["published"]:
                success_count += 1
            else:
                arxiv_count += 1
                if verbose:
                    print(f"  ⚠ Using arXiv/preprint version")
        else:
            fail_count += 1

        # Politeness delay between papers
        if len(titles) > 1:
            time.sleep(1.5)

    # Output
    output = "\n".join(all_bibtex)
    if args.output:
        output_file = args.output
        if not output_file.endswith(".bib"):
            output_file += ".bib"
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(output)
            if output:
                f.write("\n")
        if verbose:
            print(f"\n{'='*70}")
            print(f"Saved to: {output_file}")
    else:
        print(output)

    # Summary
    if verbose:
        print(f"\n{'='*70}")
        print(f"Summary: {success_count} published, {arxiv_count} arXiv, {fail_count} failed")
        print(f"{'='*70}")

    # Exit code: 0 if any success, 1 if all failed
    if fail_count == len(titles):
        sys.exit(1)


if __name__ == "__main__":
    main()
