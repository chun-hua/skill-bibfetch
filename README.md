<div align="center">

# 📚 BibTeX Fetcher

### Automated, publication-grade BibTeX retrieval for academic papers

Give it a **title** or a **messy citation string** — get back a clean BibTeX entry,
preferring the *published* journal / conference version over arXiv preprints.

<br/>

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green.svg)
![Platforms](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)
![Agents](https://img.shields.io/badge/Runs%20on-Hermes%20%7C%20Claude%20Code%20%7C%20Codex-8A2BE2)

<br/>

**Search cascade:** `DBLP → Crossref → Semantic Scholar → Google Scholar`
&nbsp;•&nbsp; fully reorderable &nbsp;•&nbsp; proxy-aware &nbsp;•&nbsp; AI citation parsing

</div>

---

## 📖 Table of Contents

- [✨ Features](#-features)
- [🎬 How It Works](#-how-it-works)
- [📦 Installation](#-installation) — [Hermes](#-hermes-agent) · [Claude Code](#-claude-code) · [Codex CLI](#-openai-codex-cli)
- [🔌 VPN / Proxy & Port Setup](#-vpn--proxy--port-setup)
- [🔀 Configuring the Search Order](#-configuring-the-search-order)
- [📊 Default Rules](#-default-rules)
- [🚀 Usage](#-usage)
- [🧩 Configuration Reference](#-configuration-reference)
- [❓ Troubleshooting](#-troubleshooting)
- [🗺️ Roadmap](#️-roadmap)

---

## ✨ Features

| | Feature |
|---|---|
| 🎯 | **4-source cascade** — DBLP → Crossref → Semantic Scholar → Google Scholar, stops at the first *published* hit |
| 🔀 | **Reorderable & skippable stages** — `--stage-order`, `--skip-stages`, or env vars; no code edits |
| 📑 | **Prefers published over preprint** — publisher-priority ranking pushes ACM/IEEE/Elsevier above arXiv |
| 🤖 | **AI citation parsing** — paste any APA/MLA string; an OpenAI-compatible model extracts title + authors |
| 🔌 | **Proxy / VPN aware** — every request routes through your proxy; port fully configurable |
| 🧩 | **Runs anywhere** — same script powers a Hermes, Claude Code, or Codex skill |
| 🪪 | **Optional API keys** — Semantic Scholar (100 req/s) & Crossref polite pool, auto-detected |
| 📦 | **Batch mode** — feed a file or stdin, write a ready-to-use `.bib` |

---

## 🎬 How It Works

Each paper flows through the cascade below. A stage **terminates** the search the moment it
finds a *published* entry; arXiv/preprint hits are held back as a fallback only.

```mermaid
flowchart TD
    A([Paper title or citation]) --> P{"--parse mode?"}
    P -- yes --> AI["🤖 AI decompose<br/>title + first author"]
    P -- no --> Q[Build search query]
    AI --> Q
    Q --> S1["1️⃣ DBLP<br/>Jaccard title match"]
    S1 -->|published| DONE([✅ Return BibTeX])
    S1 -->|miss / too generic| S2["2️⃣ Crossref<br/>publisher ranking"]
    S2 -->|published| DONE
    S2 -->|miss| S3["3️⃣ Semantic Scholar"]
    S3 -->|published| DONE
    S3 -->|miss| S4["4️⃣ Google Scholar<br/>last resort"]
    S4 -->|found| DONE
    S4 -->|all miss| FB{arXiv fallback<br/>available?}
    FB -->|yes| ARX([⚠️ Return preprint])
    FB -->|no| ERR([❌ No BibTeX found])
```

> The order shown is the **default**. You can reorder or skip any stage — see
> [Configuring the Search Order](#-configuring-the-search-order).

---

## 📦 Installation

**Prerequisites (all platforms):**

```bash
python --version            # need 3.11+
pip install -r requirements.txt   # requests (required) + scholarly (optional)
```

| Requirement | Required? | Notes |
|-------------|-----------|-------|
| Python 3.11+ | ✅ | |
| `requests` | ✅ | core HTTP client |
| `scholarly` | ⬜ | only for the Google Scholar fallback |
| VPN / proxy | ✅ | all API calls route through it |
| AI API key | ⬜ | only for `--parse` (AI citation decomposition) |

The script auto-loads keys from `~/.hermes/.env` on **every** platform, so you can keep one
shared secrets file regardless of which agent runs it.

---

### 🟣 Hermes Agent

```text
~/.hermes/skills/bibtex-fetcher/
├── SKILL.md          ← Hermes reads this for triggers + metadata
├── README.md
├── codex-skill.json
├── requirements.txt
├── references/
└── scripts/fetch_bibtex.py
```

1. Drop the folder into `~/.hermes/skills/`.
2. Add your key to `~/.hermes/.env`:
   ```env
   AI_API_KEY=sk-xxxxxxxxxxxxxxxx
   ```
3. Verify:
   ```bash
   hermes skills list | grep bibtex
   hermes run bibtex-fetcher "Deep Residual Learning for Image Recognition"
   ```

---

### 🟠 Claude Code

```text
~/.claude/skills/bibtex-fetcher/        # Windows: %USERPROFILE%\.claude\skills\
├── SKILL.md          ← Claude Code reads this for skill triggers
├── README.md
└── scripts/fetch_bibtex.py
```

1. Copy the folder into `~/.claude/skills/`.
2. Export your key (or reuse `~/.hermes/.env` — the script checks it automatically):

   <table>
   <tr><th>PowerShell <code>$PROFILE</code></th><th>Bash / Zsh</th></tr>
   <tr><td>

   ```powershell
   $env:AI_API_KEY = "sk-xxxx"
   ```

   </td><td>

   ```bash
   export AI_API_KEY="sk-xxxx"
   ```

   </td></tr>
   </table>

3. Reload the shell and test:
   ```bash
   python ~/.claude/skills/bibtex-fetcher/scripts/fetch_bibtex.py "Attention Is All You Need"
   ```

Claude Code triggers the skill automatically when you ask it to fetch BibTeX (per the
description in `SKILL.md`).

---

### 🟢 OpenAI Codex CLI

A ready-made [`codex-skill.json`](codex-skill.json) manifest ships in the repo.

```text
~/.codex/skills/bibtex-fetcher/
├── codex-skill.json   ← Codex skill manifest (name, entrypoint, env)
├── SKILL.md
├── README.md
└── scripts/fetch_bibtex.py
```

1. Copy the folder into `~/.codex/skills/`.
2. Register it (whichever your Codex version supports):

   ```bash
   export CODEX_SKILL_PATH="$HOME/.codex/skills"
   ```
   or in `~/.codex/config.json`:
   ```json
   { "skills": ["~/.codex/skills/bibtex-fetcher"] }
   ```
3. Set the key and run:
   ```bash
   export AI_API_KEY="sk-xxxx"
   python ~/.codex/skills/bibtex-fetcher/scripts/fetch_bibtex.py "Paper Title"
   ```

> **AI backend is provider-agnostic.** The key is resolved as
> `AI_API_KEY` → `DEEPSEEK_API_KEY` → `OPENAI_API_KEY`, and you can point at any
> OpenAI-compatible endpoint with `AI_BASE_URL` + `AI_MODEL` (defaults: DeepSeek).

---

## 🔌 VPN / Proxy & Port Setup

> ⚠️ **All API calls route through a proxy.** If your VPN is off, every request fails with a
> connection error. **Start the VPN first.**

The default proxy is **`http://127.0.0.1:7897`** (the standard port for **Clash / Clash Verge**).
Resolution follows this priority — *first match wins*:

```mermaid
flowchart TD
    start([Resolve proxy]) --> c1{"--proxy flag set?"}
    c1 -- yes --> u1["use --proxy value"]
    c1 -- no --> c2{"BIBTEX_PROXY set?"}
    c2 -- yes --> u2["use BIBTEX_PROXY"]
    c2 -- no --> c3{"HTTPS_PROXY / HTTP_PROXY set?"}
    c3 -- yes --> u3["use env proxy"]
    c3 -- no --> def["default → 127.0.0.1:7897"]
```

### Common clients & their default ports

| Client | Default port | Override |
|--------|--------------|----------|
| **Clash / Clash Verge** | `7897` | *(default — nothing to do)* |
| Clash for Windows | `7890` | `--proxy http://127.0.0.1:7890` |
| V2RayN | `10809` | `--proxy http://127.0.0.1:10809` |
| sing-box / Mihomo | `2080` | `--proxy http://127.0.0.1:2080` |
| Shadowsocks (local) | `1080` | `--proxy socks5://127.0.0.1:1080` |

### Set your port once (no flag every time)

<table>
<tr><th>PowerShell <code>$PROFILE</code></th><th>Bash / Zsh</th></tr>
<tr><td>

```powershell
$env:BIBTEX_PROXY = "http://127.0.0.1:7890"
```

</td><td>

```bash
export BIBTEX_PROXY="http://127.0.0.1:7890"
```

</td></tr>
</table>

### Verify the proxy is alive

```bash
curl --proxy http://127.0.0.1:7897 "https://api.crossref.org/works?query=test&rows=1"
# Should print JSON — not a connection error.
```

---

## 🔀 Configuring the Search Order

The user controls **which sources run and in what order**, without touching code.

| What | CLI flag | Environment variable | Default |
|------|----------|----------------------|---------|
| Reorder stages | `--stage-order crossref,dblp` | `BIBTEX_STAGE_ORDER` | `dblp,crossref,semantic_scholar,google_scholar` |
| Skip stages | `--skip-stages google_scholar` | `BIBTEX_SKIP_STAGES` / `BIBTEX_SKIP_SCHOLAR=1` | *(none)* |
| Per-request timeout | `--stage-timeout 40` | `BIBTEX_STAGE_TIMEOUT` | `20` (seconds) |

**Priority:** `--stage-order` flag **>** `BIBTEX_STAGE_ORDER` env **>** built-in default.
Stage names are case-insensitive and accept short aliases:

| Canonical | Aliases |
|-----------|---------|
| `dblp` | — |
| `crossref` | `cr` |
| `semantic_scholar` | `s2`, `semantic` |
| `google_scholar` | `gs`, `scholar`, `google` |

### Examples

```bash
# Non-CS paper? Put Crossref first.
python scripts/fetch_bibtex.py "CRISPR-Cas9 genome editing" --stage-order crossref,dblp,s2

# Fast batch run — drop the slow, fragile Google Scholar stage.
python scripts/fetch_bibtex.py -f papers.txt --skip-stages google_scholar

# Or persist it for the whole session:
export BIBTEX_SKIP_SCHOLAR=1

# Slow network? Give each request more time.
python scripts/fetch_bibtex.py "Title" --stage-timeout 45
```

The active cascade is printed at the top of every run so you always see what will execute:

```text
Search order: DBLP → Crossref API → Semantic Scholar
Skipped stages: google_scholar
```

---

## 📊 Default Rules

### Publisher priority (Crossref stage)

When Crossref returns several candidates, the highest-scoring **published** result wins.

```mermaid
flowchart LR
    ACM["ACM<br/>100"] --> ELS["Elsevier<br/>90"] --> SPR["Springer<br/>80"] --> IEEE["IEEE<br/>75"] --> UNI["Univ. presses<br/>50"] --> OTH["other<br/>30"] --> ARX["arXiv<br/>10"]
```

| Publisher | Base score | | Publication type | Bonus |
|-----------|-----------|---|------------------|-------|
| ACM | 100 | | `journal-article` | +20 |
| Elsevier | 90 | | `proceedings-article` | +15 |
| Springer / Springer Nature | 80 | | `book-chapter` | +5 |
| IEEE | 75 | | `posted-content` (arXiv) | −10 |
| Oxford / Cambridge / Wiley / T&F / Sage | 50 | | | |
| *(other)* | 30 | | | |
| arXiv | 10 | | | |

### Title similarity threshold (DBLP stage)

DBLP candidates are filtered by **Jaccard similarity** (stopwords removed):

| Score | Verdict |
|-------|---------|
| `< 0.50` | ❌ rejected — too different |
| `0.50 – 0.70` | ⚠️ accepted, low confidence |
| `≥ 0.70` | ✅ strong match |
| all results `< 0.70` | title too generic → fall through to the next source |

### "Is this published?" detection

| Condition | Verdict |
|-----------|---------|
| has `journal={…}` | ✅ published |
| has `booktitle={…}` + (`volume` or `pages`) | ✅ published (conference) |
| has `archiveprefix={arXiv}` / `eprint={…}` / `publisher={arxiv}` | ❌ preprint |
| has `booktitle={…}` only | ✅ published |
| none of the above | ❌ unknown |

### Retry & timeout policy

| Scenario | Behavior |
|----------|----------|
| HTTP 429 (Semantic Scholar) | wait 5 s, retry |
| HTTP 5xx | retry 3× with 1.5 s backoff |
| Connection timeout | `--stage-timeout` (default 20 s), then skip stage |
| HTTP 403 (ACL Anthology) | skip + log |
| Between papers (batch) | 1.5 s politeness delay |

---

## 🚀 Usage

```bash
# Single paper by title
python scripts/fetch_bibtex.py "Paper Title Here"

# AI-powered citation parsing (needs an AI key)
python scripts/fetch_bibtex.py --parse "Vaswani, A. et al. (2017). Attention Is All You Need. NeurIPS."

# Batch from file → .bib
python scripts/fetch_bibtex.py -f papers.txt -o references.bib

# Exclude arXiv-only results
python scripts/fetch_bibtex.py "Title" --no-arxiv

# Custom proxy port + reordered cascade + skip Scholar
python scripts/fetch_bibtex.py "Title" --proxy http://127.0.0.1:7890 \
    --stage-order crossref,dblp --skip-stages google_scholar

# Pipe from stdin
echo "Paper Title" | python scripts/fetch_bibtex.py --stdin
```

**Batch input** is one paper per line (UTF-8):

```text
Attention Is All You Need
BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding
Deep Residual Learning for Image Recognition
```

**Output** carries a source comment per entry:

```bibtex
% Source: dblp+doi:10.1109/CVPR.2016.90
@inproceedings{He_2016, title={Deep Residual Learning for Image Recognition},
  booktitle={2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR)},
  publisher={IEEE}, author={He, Kaiming and Zhang, Xiangyu and ...}, year={2016}, pages={770--778} }
```

---

## 🧩 Configuration Reference

| Environment variable | Purpose | Default |
|----------------------|---------|---------|
| `BIBTEX_PROXY` | Proxy for all requests | `http://127.0.0.1:7897` |
| `BIBTEX_STAGE_ORDER` | Search order | `dblp,crossref,semantic_scholar,google_scholar` |
| `BIBTEX_SKIP_STAGES` | Stages to skip | *(none)* |
| `BIBTEX_SKIP_SCHOLAR` | `=1` skips Google Scholar | *(unset)* |
| `BIBTEX_STAGE_TIMEOUT` | Per-request timeout (s) | `20` |
| `AI_API_KEY` / `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` | AI key for `--parse` (first found wins) | — |
| `AI_BASE_URL` | OpenAI-compatible base URL | `https://api.deepseek.com/v1` |
| `AI_MODEL` | Chat model name | `deepseek-chat` |
| `SEMANTIC_SCHOLAR_API_KEY` | Unlocks 100 req/s | — |
| `CROSSREF_MAILTO` | Crossref polite pool (50 req/s) | — |

CLI flags: `--stage-order`, `--skip-stages`, `--stage-timeout`, `--proxy`, `--parse`,
`--no-arxiv`, `-f/--file`, `-o/--output`, `--stdin`, `-q/--quiet`. Run `--help` for all.

---

## ❓ Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `ConnectionError` / `ProxyError` | VPN off / wrong port | Start VPN; match `--proxy` to your client's port |
| `No API key … skipping decomposition` | `--parse` without a key | Set `AI_API_KEY` (or reuse `~/.hermes/.env`) |
| DBLP returns the wrong paper | generic/common title | Append the first author surname, or use `--parse` |
| ACL paper has empty `title={}` | ACL Anthology DOI quirk | Fill the title manually — DOI/authors/venue are correct |
| Semantic Scholar 429 loop | free-tier rate limit | Set `SEMANTIC_SCHOLAR_API_KEY` |
| Google Scholar hangs | Google anti-scraping | `--skip-stages google_scholar` or `BIBTEX_SKIP_SCHOLAR=1` |
| `UnicodeEncodeError` on Windows | legacy GBK console | Already handled — output is forced to UTF-8 |

---

## 🗺️ Roadmap

- [ ] **`--similarity-threshold`** — expose the DBLP Jaccard cutoffs as flags
- [ ] **Result caching** — local `.bibtex-cache/` to avoid re-fetching across runs
- [ ] **ACL title backfill** — secondary fetch to repair empty `title={}` from ACL DOIs
- [ ] **`.bib` de-duplication** — merge/skip entries already present in the output file
- [ ] **Per-stage timeout** — independent timeout per source (currently one global value)

**Done** ✅ — OpenAI-compatible AI backend · configurable stage order & skips ·
per-request timeout · Semantic Scholar key · Crossref polite pool · Codex manifest ·
UTF-8 console safety.

### Known limitations

- Google Scholar scraping is inherently fragile and degrades over time.
- ACL Anthology DOIs return empty `title={}` via content negotiation.
- DBLP coverage is sparse for papers before ~2005.
- `--parse` needs a paid/keyed AI endpoint; there is no free decomposition fallback.

---

<div align="center">

**License:** [MIT](LICENSE) &nbsp;•&nbsp; Built as a portable skill for **Hermes · Claude Code · Codex**

</div>
