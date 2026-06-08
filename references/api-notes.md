# API Notes — BibTeX Fetcher

## Endpoints Used

| Stage | API | Endpoint | Rate Limit | Auth |
|-------|-----|----------|------------|------|
| 1 | DBLP | `https://dblp.org/search/publ/api` | ~1 req/s (unstated) | None |
| 2 | Crossref | `https://api.crossref.org/works` | 50 req/s (polite pool) | None |
| - | DOI Resolver | `https://doi.org/{DOI}` | High | None |
| 3 | Semantic Scholar | `https://api.semanticscholar.org/graph/v1/paper/search` | 1 req/s (anon), 100/s (key) | Optional key |
| 4 | Google Scholar | Via `scholarly` library | Very low (~5-10/min) | None |

## DBLP Search API

**URL:** `https://dblp.org/search/publ/api`

**Parameters:**
- `q` — search query (space-separated terms)
- `format` — `json` or `xml`
- `h` — max results (default 30, max 1000)

**Response fields used:**
- `result.hits.hit[].info.title` — paper title
- `result.hits.hit[].info.doi` — DOI (may be null)
- `result.hits.hit[].info.venue` — publication venue
- `result.hits.hit[].info.year` — publication year
- `result.hits.hit[].info.type` — publication type
- `result.hits.hit[].info.authors.author[]` — author list
- `result.hits.hit[].info.url` — DBLP record URL

**Notes:**
- Best for CS papers (conferences, journals)
- No rate limit stated, but be polite (~1 req/s)
- Older papers (<2018) may lack DOI
- Venue names use abbreviated forms (e.g., "NIPS", "CVPR", "CoRR")

## Crossref API

**URL:** `https://api.crossref.org/works`

**Parameters:**
- `query` — search query
- `rows` — max results (max 1000)
- `sort` — `relevance` (default), `score`, `published`
- `filter` — date range, type, etc.

**Response fields used:**
- `message.items[].DOI` — DOI
- `message.items[].title[]` — paper title
- `message.items[].publisher` — publisher name
- `message.items[].container-title[]` — journal/conference name
- `message.items[].type` — `journal-article`, `proceedings-article`, `book-chapter`, `posted-content`
- `message.items[].author[]` — author list

**Rate limit:** 50 req/s without API key (polite pool). Add `mailto:` parameter for better service.

**Notes:**
- Covers all disciplines, not just CS
- Some predatory publishers re-register popular papers with fake DOIs
- Filter by publisher or type to improve relevance

## DOI Content Negotiation

**URL:** `https://doi.org/{DOI}`

**Headers:** `Accept: application/x-bibtex; charset=utf-8`

**Response:** Raw BibTeX text (not JSON). Follows 302/303 redirects to the publisher's BibTeX endpoint.

**Notes:**
- Works for most publishers with Crossref-registered DOIs
- BibTeX quality varies by publisher:
  - **ACM:** Excellent — full metadata including journal, volume, pages
  - **IEEE:** Good — conference/booktitle, pages, DOI
  - **Elsevier/Springer:** Good — journal, volume, pages, ISSN
  - **ACL Anthology:** Poor — often missing title, truncated booktitle
  - **arXiv:** Good — eprint, archivePrefix, but marked as `@misc`
- Citation key format varies by publisher (no standard)

## Semantic Scholar API

**URL:** `https://api.semanticscholar.org/graph/v1/paper/search`

**Parameters:**
- `query` — search query
- `limit` — max results (max 100)
- `fields` — comma-separated field list

**Key fields:**
- `title`, `externalIds` (DOI, ArXiv, etc.), `publicationVenue`, `year`, `publicationTypes`, `citationCount`

**Rate limit:** 1 req/s without key, 100 req/s with API key.
Get key: https://www.semanticscholar.org/product/api#api-key-form

**Notes:**
- Returns JSON (easier to parse than DBLP XML)
- Good coverage of recent papers
- May miss very new papers (indexing delay)
- Rate limit is strict — use sparingly

## Google Scholar (via scholarly)

**Library:** `scholarly` (`pip install scholarly`)

**Key functions:**
- `scholarly.search_pubs(query)` — search publications
- `scholarly.bibtex(pub)` — get BibTeX for a result

**Notes:**
- No official API — scraping-based, fragile
- Google aggressively blocks automated access
- Proxy required (set via `scholarly.use_proxy()`)
- May require CAPTCHA solving
- Use only as last resort
- Expect timeouts and failures

## Proxy Configuration

All HTTP requests go through the proxy. The proxy is set via:

```python
os.environ['HTTP_PROXY'] = proxy_url
os.environ['HTTPS_PROXY'] = proxy_url
```

Proxy URL is auto-detected from:
1. `HTTPS_PROXY` env var
2. `HTTP_PROXY` env var
3. `BIBTEX_PROXY` env var
4. Default: `http://127.0.0.1:7897`

The `requests` library respects these environment variables automatically. No special adapter needed.

## Publisher Priority Table

Used by Crossref stage to rank results:

| Publisher | Priority | Notes |
|-----------|----------|-------|
| ACM | 100 | Top CS publisher |
| Elsevier | 90 | Major scientific publisher |
| Springer / Springer Nature | 80 | Major scientific publisher |
| IEEE | 75 | Engineering/CS |
| Oxford UP, Cambridge UP, Wiley, Taylor & Francis, Sage | 50 | University presses |
| Other | 30 | Default |
| arXiv (posted-content) | 10 | Last resort |

Type bonuses:
- `journal-article`: +20
- `proceedings-article`: +15
- `book-chapter`: +5
- `posted-content`: -10

## Error Handling Strategy

| Error | Handling |
|-------|----------|
| Connection timeout (20s) | Log to stderr, continue to next source |
| HTTP 429 (rate limit) | Semantic Scholar: wait 5s, retry once |
| HTTP 403 (forbidden) | Log, skip (ACM direct access blocked) |
| HTTP 5xx (server error) | Retry 3x with 1.5s backoff |
| DOI content negotiation returns empty | Skip that DOI, try next result |
| DBLP returns 0 hits | Proceed to Crossref |
| All sources exhausted | Return error dict, exit code 1 |
| scholarly ImportError | Skip Google Scholar stage |
| scholarly timeout | Skip result, continue |

## Testing Notes

Fast connectivity tests (no VPN needed but recommended):
```bash
# Test DOI resolution
curl -H "Accept: application/x-bibtex" -L "https://doi.org/10.1145/3716393"

# Test DBLP search
curl "https://dblp.org/search/publ/api?q=Deep+Residual+Learning&format=json&h=3"

# Test Crossref search
curl "https://api.crossref.org/works?query=Deep+Residual+Learning&rows=3"
```
