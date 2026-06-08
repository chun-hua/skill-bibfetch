---
name: bibtex-fetcher
description: "Use when the user needs to retrieve BibTeX citations for academic papers. Searches DBLP → Crossref → Semantic Scholar → Google Scholar in a configurable cascade, preferring published journal/conference versions over arXiv preprints. Supports batch processing, reorderable/skippable search stages, and runs under Hermes, Claude Code, or Codex. Requires a VPN proxy (default 127.0.0.1:7897)."
version: 1.1.0
author: Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [research, bibtex, citation, academic, papers, crossref, dblp]
    related_skills: [arxiv, ocr-and-documents]
---

# BibTeX Fetcher

Automated BibTeX citation retrieval for academic papers. Multi-source cascade search with publisher preference ranking.

## Overview

Given one or more paper titles, this skill searches multiple academic databases in sequence to find the best BibTeX entry. It prefers published journal/conference versions over arXiv preprints, and constructs BibTeX from metadata when DOIs are unavailable.

**Search order:** DBLP → Crossref → Semantic Scholar → Google Scholar

**Publisher preference:** ACM > Elsevier > Springer > IEEE > other > arXiv

**Key features:**
- DOI content negotiation for clean, authoritative BibTeX
- Jaccard title similarity filtering to avoid wrong-paper matches
- DBLP metadata → BibTeX constructor (for papers without DOIs)
- Batch processing (file input or multiple CLI args)
- VPN proxy auto-detection (default: `http://127.0.0.1:7897`)

## When to Use

- User asks for BibTeX of a paper by title
- Building a `.bib` reference file for LaTeX
- Batch citation retrieval from a paper list
- "Get me the BibTeX for X paper"
- "Download citations for these papers"

Do NOT use for:
- Papers the user already has a DOI for (just use DOI content negotiation directly)
- Full-text search or paper reading (use `arxiv` or `ocr-and-documents` skills)
- Citation count / impact analysis (use Semantic Scholar API directly)

## Quick Start

```bash
# Plain title (fast, no AI)
python scripts/fetch_bibtex.py "Paper Title Here"

# Citation parsing (AI-powered — best for formatted citations)
python scripts/fetch_bibtex.py --parse "Author, A. (2024). Title. Venue."

# Batch from file (plain titles)
python scripts/fetch_bibtex.py -f papers.txt -o references.bib

# Batch from file (formatted citations — one per line)
python scripts/fetch_bibtex.py --parse -f citations.txt -o references.bib

# Multiple papers from CLI
python scripts/fetch_bibtex.py "Title 1" "Title 2" "Title 3" -o refs.bib

# Exclude arXiv-only results
python scripts/fetch_bibtex.py "Paper Title" --no-arxiv

# Custom proxy
python scripts/fetch_bibtex.py "Paper Title" --proxy http://127.0.0.1:7890

# Reorder the search cascade (Crossref first)
python scripts/fetch_bibtex.py "Paper Title" --stage-order crossref,dblp

# Skip the slow Google Scholar stage in batch runs
python scripts/fetch_bibtex.py -f papers.txt --skip-stages google_scholar

# Pipe from stdin
echo "Paper Title" | python scripts/fetch_bibtex.py --stdin
```

### AI Citation Parsing (`--parse`)

When `--parse` is set, each input line is treated as a **raw citation string** (APA, MLA, author-year, or any common format) rather than a plain title. The script calls DeepSeek to decompose it into structured fields:

```
Input:  "Zheng, B., Hou, Y., Lu, H., ... (2024). Adapting Large Language Models by Integrating Collaborative Semantics for Recommendation. 2024"
Output: title="Adapting Large Language Models by Integrating Collaborative Semantics for Recommendation"
        authors="Zheng, B., Hou, Y., ..."
        year="2024"
        → Search query: "title + Zheng"
```

The author-augmented query dramatically improves search accuracy, especially for:
- **Papers with very common/generic titles** (e.g., "Attention Is All You Need")
- **Papers with short titles** that match many derivative works
- **Formatted citations copied from reference sections**

**Requirements:** An OpenAI-compatible API key must be set — the script resolves `AI_API_KEY` → `DEEPSEEK_API_KEY` → `OPENAI_API_KEY` (auto-loaded from `~/.hermes/.env`). Point at any provider with `AI_BASE_URL` and `AI_MODEL` (defaults: DeepSeek).

## How It Works

### Stage 1: DBLP (primary — best for CS papers)

DBLP is the primary search engine because it has excellent coverage of computer science conferences and journals, with clean metadata.

1. Searches DBLP with the paper title
2. Computes Jaccard similarity between query and result titles (filtering stopwords)
3. If similarity ≥ 0.50 → checks for DOI:
   - Has DOI → fetches BibTeX via DOI content negotiation
   - No DOI but has venue → constructs BibTeX from DBLP metadata
4. If ALL DBLP results have similarity < 0.70 → skips to Crossref (title too generic)

### Stage 2: Crossref (secondary — broad coverage)

Crossref covers all disciplines. Good for non-CS papers and as backup.

1. Searches Crossref API
2. Ranks results by publisher priority (ACM=100, Elsevier=90, Springer=80, IEEE=75)
3. For each candidate: fetches BibTeX via DOI content negotiation
4. Returns first "published" result (has journal/booktitle field)

### Stage 3: Semantic Scholar (tertiary)

1. Searches Semantic Scholar API
2. Uses externalIds.DOI for content negotiation
3. Rate-limited: retries after 5s on 429

### Stage 4: Google Scholar (last resort)

Uses `scholarly` Python library. Slowest and least reliable due to anti-scraping measures. Only used when all other sources fail.

### BibTeX Publication Detection

The `_is_published_bibtex()` function uses regex to detect whether a BibTeX entry represents a published work:

- **Published signals:** `journal={...}`, `booktitle={...}` + volume/pages
- **arXiv signals:** `archiveprefix={arXiv}`, `eprint={...}`, `publisher={arxiv}`
- **Strong published:** has journal field → True
- **Book chapter:** has booktitle + (volume or pages) → True
- **arXiv:** has archiveprefix/eprint → False

## Batch Mode

Create a text file with one paper title per line:

```
A Bi-Step Grounding Paradigm for Large Language Models in Recommendation Systems
Attention Is All You Need
BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding
Deep Residual Learning for Image Recognition
```

Then:
```bash
python scripts/fetch_bibtex.py -f papers.txt -o references.bib
```

Output:
```bibtex
% Source: dblp+doi:10.1145/3716393
@article{Bao_2025, title={A Bi-Step Grounding Paradigm...}, journal={ACM Transactions on Recommender Systems}, ...}

% Source: dblp+doi:10.1109/CVPR.2016.90
@inproceedings{He_2016, title={Deep Residual Learning...}, booktitle={2016 IEEE Conference on Computer Vision...}, ...}
```

## Proxy Configuration

The script auto-detects proxy from environment variables:
1. `HTTPS_PROXY` / `HTTP_PROXY`
2. `BIBTEX_PROXY` (skill-specific)
3. Falls back to `http://127.0.0.1:7897`

Override with `--proxy` flag:
```bash
python scripts/fetch_bibtex.py "Title" --proxy http://127.0.0.1:7890
```

## Search-Stage Configuration

The cascade is fully configurable without editing code:

| Setting | CLI flag | Env var | Default |
|---------|----------|---------|---------|
| Stage order | `--stage-order dblp,crossref,…` | `BIBTEX_STAGE_ORDER` | `dblp,crossref,semantic_scholar,google_scholar` |
| Skip stages | `--skip-stages google_scholar` | `BIBTEX_SKIP_STAGES` / `BIBTEX_SKIP_SCHOLAR=1` | (none) |
| Per-request timeout | `--stage-timeout 40` | `BIBTEX_STAGE_TIMEOUT` | `20` |

Stage names accept aliases: `cr`=crossref, `s2`=semantic_scholar, `gs`/`scholar`=google_scholar.

Optional API keys: `SEMANTIC_SCHOLAR_API_KEY` (100 req/s), `CROSSREF_MAILTO` (Crossref polite pool, 50 req/s).

## Common Pitfalls

1. **Ultra-common paper titles fail on DBLP.**
   "Attention Is All You Need" is so generic that DBLP returns dozens of derivative papers but not the original. The skill detects this (all Jaccard scores < 0.70) and falls back to Crossref/Scholar. For best results with very common titles, add author names: `"Attention Is All You Need Vaswani"`.

2. **ACL Anthology DOIs return incomplete BibTeX.**
   Papers from ACL conferences (e.g., `10.18653/V1/N19-1423`) often have empty `title={}` in DOI content negotiation. The resulting BibTeX is functional (DOI, authors, venue, year, pages are present) but the title needs manual completion.

3. **Semantic Scholar rate limiting.**
   The free tier allows ~1 request/second. The skill includes retry logic (3 retries with 1.5s backoff), but batch processing may hit limits. Apply for a free API key at semanticscholar.org for 100 req/s.

4. **Google Scholar anti-scraping.**
   The `scholarly` library is fragile — Google aggressively blocks automated access. It's the last resort and may time out. For critical citations, ensure the title is specific enough for DBLP or Crossref to find it.

5. **DBLP has no DOI for older papers.**
   Papers published before ~2018 may not have a DOI on DBLP. The skill falls back to constructing BibTeX from DBLP metadata (authors, venue, year, title). This produces functional but less metadata-rich BibTeX.

6. **Proxy must be running before use.**
   All API calls go through the proxy. If the VPN is off, the script will fail with connection errors. Start the VPN first.

7. **Citation key format varies by source.**
   DOI content negotiation returns keys like `Bao_2025`. DBLP-constructed keys follow `FirstAuthorLastNameYear_FirstWord` pattern. Be aware these may differ from your bibliography style requirements.

## Verification Checklist

- [ ] VPN proxy running on port 7897 (or custom port set via `--proxy`)
- [ ] Python 3.11+ with `requests` installed
- [ ] `scholarly` installed for Google Scholar fallback (`pip install scholarly`)
- [ ] Test with a known paper: `python scripts/fetch_bibtex.py "Deep Residual Learning for Image Recognition"`
- [ ] For batch: input file has one title per line, UTF-8 encoded
- [ ] Output file specified with `-o` flag (otherwise prints to stdout)

## API Reference

See `references/api-notes.md` for detailed API endpoint documentation, rate limits, and authentication requirements.

## One-Shot Recipes

### Get BibTeX for a single paper (plain title)
```bash
cd F:\Desktop\Projects\Agents\skills\bibtex-fetcher
python scripts/fetch_bibtex.py "A Bi-Step Grounding Paradigm for Large Language Models in Recommendation Systems"
```

### Parse a formatted citation and get BibTeX
```bash
python scripts/fetch_bibtex.py --parse "Zheng, B., Hou, Y., Lu, H., Chen, Y., Zhao, W. X., Chen, M., & Wen, J.-R. (2024). Adapting Large Language Models by Integrating Collaborative Semantics for Recommendation. 2024"
```

### Batch download for a reading list (plain titles)
```bash
python scripts/fetch_bibtex.py -f reading_list.txt -o library.bib --no-arxiv
```

### Batch from formatted citations
```bash
python scripts/fetch_bibtex.py --parse -f citations.txt -o library.bib
```

### Fix a broken citation (add author context)
```bash
python scripts/fetch_bibtex.py "Attention Is All You Need Vaswani Shazeer"
# Or better yet, paste the full citation:
python scripts/fetch_bibtex.py --parse "Vaswani, A. et al. (2017). Attention Is All You Need. NeurIPS."
```
