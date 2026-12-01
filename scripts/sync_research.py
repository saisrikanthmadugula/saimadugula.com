#!/usr/bin/env python3
"""Automated research publication & citation sync for saimadugula.com.

Sources:
1. arXiv Atom API + official arXiv author page (madugula_s_1)
2. Deterministic alphaXiv URL mapping (https://www.alphaxiv.org/abs/<id>)
3. ORCID Public API (0000-0001-6479-8443) for non-arXiv works (deduplicated against arXiv, DOI, URL, and title)
4. OpenAlex API (free, no API key) for live citation counts

Merges cleanly with data/manual_publications.json and writes:
- public/data/publications.json
- public/llms.txt
- public/sitemap.xml
"""

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANUAL_PATH = ROOT / "data" / "manual_publications.json"
OUT_PUBS_PATH = ROOT / "public" / "data" / "publications.json"
OUT_LLMS_PATH = ROOT / "public" / "llms.txt"
OUT_SITEMAP_PATH = ROOT / "public" / "sitemap.xml"

ORCID_ID = "0000-0001-6479-8443"
ARXIV_AUTHOR_PAGE = "https://arxiv.org/a/madugula_s_1.html"
CONTACT_EMAIL = "hello@saimadugula.com"
USER_AGENT = f"SaiMadugulaSiteSync/2.1 (mailto:{CONTACT_EMAIL})"

ATOM_NS = {
    "a": "http://www.w3.org/2005/Atom",
    "arxiv": "http://arxiv.org/schemas/atom",
}


def fetch_url(url: str, accept: str = "*/*", timeout: int = 35) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": accept},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())


def title_prefix_key(title: str) -> str:
    """Normalized main title before subtitle colon, used to catch subtitle variants."""
    main_part = (title or "").split(":", 1)[0]
    normed = norm_title(main_part)
    return normed if len(normed) >= 24 else ""


def norm_doi(doi: str) -> str:
    d = (doi or "").strip().lower()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d)
    return d


def extract_arxiv_id(text: str) -> str:
    if not text:
        return ""
    m = re.search(r"(?:arxiv\.org/(?:abs|pdf)/|10\.48550/arxiv\.|arxiv:)(\d{4}\.\d{4,5})", text, re.I)
    return m.group(1) if m else ""


def norm_url(url: str) -> str:
    u = (url or "").strip().lower()
    u = re.sub(r"^https?://(www\.)?", "", u)
    return u.rstrip("/")


def is_target_author(name: str) -> bool:
    clean = re.sub(r"\s+", " ", (name or "").strip().lower())
    if "madugula" not in clean:
        return False
    if "swaroop" in clean or "ruizhong" in clean:
        return False
    return ("sai" in clean and "srikanth" in clean) or clean.startswith("s. s. madugula") or clean.startswith("s.s. madugula")


def is_excluded_work(paper: dict) -> bool:
    title = (paper.get("title") or "").lower()
    authors = " ".join(paper.get("authors") or []).lower()
    pid = str(paper.get("id") or "").lower()
    if "swaroop" in authors or "ruizhong" in authors or "passkey entry protocol" in title or "2101.09381" in pid:
        return True
    if "distributed ledger infrastructure for fiat-referenced assets" in title or "ifsca tokenization network" in title:
        return True
    return False


def infer_topic(title: str, categories: list) -> str:
    text = (title + " " + " ".join(categories)).lower()
    if any(k in text for k in ("invoice", "trade-credit", "trade credit", "receivables", "clearing")):
        return "trade-credit"
    if any(k in text for k in ("kelly", "rkamm", "defi", "tokenization", "ifsc", "lending", "rwa")):
        return "defi-rkamm"
    if any(k in text for k in ("shap", "explainable", "credit scoring", "loan pricing")):
        return "explainable-ai"
    if any(k in text for k in ("agent", "hall", "nhas", "loyalty", "openclaw", "cs.ma")):
        return "agentic-systems"
    return "defi-rkamm"


def parse_arxiv_entries(xml_bytes: bytes) -> list:
    root = ET.fromstring(xml_bytes)
    results = []
    for entry in root.findall("a:entry", ATOM_NS):
        abs_url = (entry.findtext("a:id", "", ATOM_NS) or "").strip()
        m = re.search(r"arxiv\.org/abs/([^/?#]+)", abs_url)
        if not m:
            continue
        paper_id = re.sub(r"v\d+$", "", m.group(1))
        authors = [
            (a.findtext("a:name", "", ATOM_NS) or "").strip()
            for a in entry.findall("a:author", ATOM_NS)
        ]
        if not any(is_target_author(a) for a in authors):
            continue
        title = re.sub(r"\s+", " ", (entry.findtext("a:title", "", ATOM_NS) or "")).strip()
        abstract = re.sub(r"\s+", " ", (entry.findtext("a:summary", "", ATOM_NS) or "")).strip()
        published = (entry.findtext("a:published", "", ATOM_NS) or "")[:10]
        categories = [
            c.attrib.get("term", "")
            for c in entry.findall("a:category", ATOM_NS)
            if c.attrib.get("term")
        ]
        summary = abstract if len(abstract) <= 340 else abstract[:337].rsplit(" ", 1)[0] + "..."
        results.append({
            "id": paper_id,
            "source": "arXiv",
            "title": title,
            "authors": authors,
            "date": published or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "venue": f"arXiv:{paper_id}",
            "topic": infer_topic(title, categories),
            "categories": categories,
            "summary": summary,
            "links": {
                "abstract": f"https://arxiv.org/abs/{paper_id}",
                "pdf": f"https://arxiv.org/pdf/{paper_id}",
                "alphaXiv": f"https://www.alphaxiv.org/abs/{paper_id}",
            },
            "citationCount": 0,
            "featured": False,
        })
    return results


def fetch_arxiv_papers() -> list:
    found = {}
    author_ids = set()
    try:
        html_bytes = fetch_url(ARXIV_AUTHOR_PAGE, accept="text/html")
        html_text = html_bytes.decode("utf-8", errors="ignore")
        for match in re.findall(r"/abs/(\d{4}\.\d{4,5})", html_text):
            author_ids.add(match)
    except Exception as exc:
        print(f"[warn] arXiv author page fetch failed: {exc}", file=sys.stderr)

    if author_ids:
        try:
            id_list = ",".join(sorted(author_ids))
            url = f"https://export.arxiv.org/api/query?id_list={urllib.parse.quote(id_list)}&max_results=100"
            for paper in parse_arxiv_entries(fetch_url(url, accept="application/atom+xml")):
                found[paper["id"]] = paper
        except Exception as exc:
            print(f"[warn] arXiv id_list API fetch failed: {exc}", file=sys.stderr)

    try:
        query = urllib.parse.urlencode({
            "search_query": 'au:"Madugula"',
            "start": 0,
            "max_results": 100,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
        })
        url = f"https://export.arxiv.org/api/query?{query}"
        for paper in parse_arxiv_entries(fetch_url(url, accept="application/atom+xml")):
            found.setdefault(paper["id"], paper)
    except Exception as exc:
        print(f"[warn] arXiv author search API fetch failed: {exc}", file=sys.stderr)

    return list(found.values())


def fetch_orcid_works() -> list:
    works = []
    url = f"https://pub.orcid.org/v3.0/{ORCID_ID}/works"
    try:
        raw = json.loads(fetch_url(url, accept="application/json").decode("utf-8"))
        for group in raw.get("group", []):
            summaries = group.get("work-summary", [])
            if not summaries:
                continue
            ws = summaries[0]
            title = (
                ((ws.get("title") or {}).get("title") or {}).get("value") or ""
            ).strip()
            if not title:
                continue
            pub_date = ws.get("publication-date") or {}
            year = ((pub_date.get("year") or {}).get("value") or "").strip()
            month = ((pub_date.get("month") or {}).get("value") or "01").strip().zfill(2)
            day = ((pub_date.get("day") or {}).get("value") or "01").strip().zfill(2)
            date_str = f"{year}-{month}-{day}" if year else datetime.now(timezone.utc).strftime("%Y-%m-%d")

            venue = ((ws.get("journal-title") or {}).get("value") or "Preprint / Publication").strip()
            ext_ids = ((ws.get("external-ids") or {}).get("external-id") or [])
            doi = None
            arxiv_id = None
            for eid in ext_ids:
                etype = (eid.get("external-id-type") or "").lower()
                eval_str = (eid.get("external-id-value") or "").strip()
                if etype == "doi" and eval_str:
                    doi = eval_str
                    if not arxiv_id:
                        arxiv_id = extract_arxiv_id(eval_str) or None
                elif etype == "arxiv" and eval_str:
                    arxiv_id = re.sub(r"v\d+$", "", eval_str.replace("arXiv:", "").strip())

            link_url = ((ws.get("url") or {}).get("value") or "").strip()
            if not arxiv_id and link_url:
                arxiv_id = extract_arxiv_id(link_url) or None
            if not link_url and doi:
                link_url = f"https://doi.org/{doi}"

            links = {}
            if arxiv_id:
                links["abstract"] = f"https://arxiv.org/abs/{arxiv_id}"
                links["pdf"] = f"https://arxiv.org/pdf/{arxiv_id}"
                links["alphaXiv"] = f"https://www.alphaxiv.org/abs/{arxiv_id}"
            elif link_url:
                links["abstract"] = link_url

            works.append({
                "id": arxiv_id or (f"doi-{doi}" if doi else f"orcid-{ws.get('put-code', norm_title(title)[:16])}"),
                "source": "arXiv" if arxiv_id else "ORCID",
                "title": title,
                "authors": ["Sai Srikanth Madugula"],
                "date": date_str,
                "venue": f"arXiv:{arxiv_id}" if arxiv_id else venue,
                "topic": infer_topic(title, [venue]),
                "categories": [venue] if venue else [],
                "summary": f"Indexed via ORCID ({venue}).",
                "links": links,
                "doi": doi,
                "citationCount": 0,
                "featured": False,
            })
    except Exception as exc:
        print(f"[warn] ORCID API fetch failed: {exc}", file=sys.stderr)
    return works


def fetch_openalex_citations() -> dict:
    citations = {}
    url = (
        f"https://api.openalex.org/works?"
        f"filter=author.orcid:https://orcid.org/{ORCID_ID}&per-page=100&mailto={urllib.parse.quote(CONTACT_EMAIL)}"
    )
    try:
        data = json.loads(fetch_url(url, accept="application/json").decode("utf-8"))
        for work in data.get("results", []):
            count = int(work.get("cited_by_count") or 0)
            title = work.get("display_name") or work.get("title") or ""
            doi = norm_doi(work.get("doi") or "")
            ax_id = extract_arxiv_id(doi) or extract_arxiv_id(work.get("id") or "")
            if title:
                citations[norm_title(title)] = max(citations.get(norm_title(title), 0), count)
                pk = title_prefix_key(title)
                if pk:
                    citations[f"prefix:{pk}"] = max(citations.get(f"prefix:{pk}", 0), count)
            if doi:
                citations[f"doi:{doi}"] = max(citations.get(f"doi:{doi}", 0), count)
            if ax_id:
                citations[f"arxiv:{ax_id}"] = max(citations.get(f"arxiv:{ax_id}", 0), count)
    except Exception as exc:
        print(f"[warn] OpenAlex API fetch failed: {exc}", file=sys.stderr)
    return citations


def write_llms_txt(data: dict) -> None:
    lines = [
        "# Sai Srikanth Madugula",
        "",
        "> Lead Product Owner at IWS India (client: Collinson Group — Priority Pass, LoungeKey, MCAE) and PhD Scholar in Computer Science and Engineering (AI/ML & Blockchain) at Woxsen University.",
        "",
        "## Primary Links",
        "- Website: https://saimadugula.com/",
        "- Interactive CV: https://cv.saimadugula.com/",
        "- Blog: https://blog.saimadugula.com/",
        "- Email: hello@saimadugula.com",
        f"- ORCID: https://orcid.org/{ORCID_ID}",
        "- Google Scholar: https://scholar.google.com/citations?user=d7IeSFAAAAAJ&hl=en",
        f"- arXiv Author Profile: {ARXIV_AUTHOR_PAGE}",
        "- alphaXiv Profile: https://www.alphaxiv.org/@sai-srikanth-madugula",
        "- GitHub: https://github.com/saisrikanthmadugula",
        "- Hugging Face: https://huggingface.co/madugula",
        "- Ollama: https://ollama.com/madugula",
        "- LinkedIn: https://linkedin.com/in/saisrikanthmadugula",
        "- X: https://x.com/saismadugula",
        "",
        "## Education",
        "- PhD in Computer Science and Engineering (AI/ML & Blockchain), Woxsen University (2023–2027, GPA 4.0)",
        "- Executive Post Graduate Certificate (EPGC) in Building AI Products, Systems and Services, IIT Kharagpur (2026–2027)",
        "- Post-Graduate Diploma in Accounting, University of British Columbia (UBC Sauder School of Business, 2014–2016)",
        "- MBA (PGDM), Indian Institute of Management Ahmedabad (IIM-A, 2011–2013)",
        "- B.E. in Electronics and Communication Engineering (ECE), Osmania University (2004–2008)",
        "",
        "## Research Publications & Preprints",
    ]
    for p in data.get("papers", []):
        url = (p.get("links") or {}).get("abstract") or (p.get("links") or {}).get("pdf") or ""
        ax = (p.get("links") or {}).get("alphaXiv")
        extra = f" | alphaXiv: {ax}" if ax else ""
        lines.append(f"- {p['title']} ({p.get('venue', p.get('source', ''))}, {p.get('date', '')}): {url}{extra}")
    lines.extend([
        "",
        "## Open-Source Research Artifacts",
        "- rkAMM-Simulation-Framework: https://github.com/saisrikanthmadugula/rkAMM-Simulation-Framework",
        "- HALL-NHAS-Simulation: https://github.com/saisrikanthmadugula/HALL-NHAS-Simulation",
        "- Hugging Face Models (madugula/finbert-sme-risk): https://huggingface.co/madugula",
        "- Ollama Local Models: https://ollama.com/madugula",
    ])
    OUT_LLMS_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_sitemap(today: str) -> None:
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://saimadugula.com/</loc>
    <lastmod>{today}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>https://saimadugula.com/llms.txt</loc>
    <lastmod>{today}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>0.6</priority>
  </url>
</urlset>
"""
    OUT_SITEMAP_PATH.write_text(xml, encoding="utf-8")


def register_keys(paper: dict, pid: str, lookup: dict) -> None:
    """Register all canonical identifiers for a record so duplicates map back to it."""
    lookup[f"id:{pid.lower()}"] = pid
    nt = norm_title(paper.get("title", ""))
    if nt:
        lookup.setdefault(f"title:{nt}", pid)
    pk = title_prefix_key(paper.get("title", ""))
    if pk:
        lookup.setdefault(f"prefix:{pk}", pid)
    doi = norm_doi(paper.get("doi", ""))
    if doi:
        lookup.setdefault(f"doi:{doi}", pid)
    ax_id = (
        extract_arxiv_id(pid)
        or extract_arxiv_id(doi)
        or extract_arxiv_id((paper.get("links") or {}).get("abstract", ""))
    )
    if ax_id:
        lookup.setdefault(f"arxiv:{ax_id}", pid)
        lookup.setdefault(f"doi:10.48550/arxiv.{ax_id}", pid)
    for url_val in (paper.get("links") or {}).values():
        nu = norm_url(url_val)
        if nu:
            lookup.setdefault(f"url:{nu}", pid)


def find_existing_id(incoming: dict, lookup: dict) -> str:
    pid = incoming.get("id", "")
    doi = norm_doi(incoming.get("doi", ""))
    ax_id = (
        extract_arxiv_id(pid)
        or extract_arxiv_id(doi)
        or extract_arxiv_id((incoming.get("links") or {}).get("abstract", ""))
    )
    nt = norm_title(incoming.get("title", ""))
    pk = title_prefix_key(incoming.get("title", ""))

    candidate_keys = [f"id:{pid.lower()}"]
    if ax_id:
        candidate_keys.extend([f"arxiv:{ax_id}", f"id:{ax_id}", f"doi:10.48550/arxiv.{ax_id}"])
    if doi:
        candidate_keys.append(f"doi:{doi}")
    if nt:
        candidate_keys.append(f"title:{nt}")
    if pk:
        candidate_keys.append(f"prefix:{pk}")
    for url_val in (incoming.get("links") or {}).values():
        nu = norm_url(url_val)
        if nu:
            candidate_keys.append(f"url:{nu}")

    for k in candidate_keys:
        if k in lookup:
            return lookup[k]
    return ""


def merge_into_original(original: dict, duplicate: dict) -> None:
    """Keep original record intact while absorbing missing links, DOI, or higher citation count."""
    original.setdefault("links", {})
    for k, v in (duplicate.get("links") or {}).items():
        if v and not original["links"].get(k):
            original["links"][k] = v
    if duplicate.get("doi") and not original.get("doi"):
        original["doi"] = duplicate["doi"]
    dup_c = int(duplicate.get("citationCount") or 0)
    if dup_c > int(original.get("citationCount") or 0):
        original["citationCount"] = dup_c


def deduplicate_papers(papers: list) -> list:
    """Remove ORCID duplicate entries while preserving original curated/arXiv records."""
    source_rank = {"arXiv": 0, "Preprints.org": 1, "Research Square": 1, "ORCID": 2}
    ordered = sorted(
        papers,
        key=lambda p: (
            0 if p.get("source") != "ORCID" else 1,
            source_rank.get(p.get("source", ""), 1),
        ),
    )
    kept = {}
    lookup = {}
    for item in ordered:
        if is_excluded_work(item):
            continue
        existing_id = find_existing_id(item, lookup)
        if existing_id:
            merge_into_original(kept[existing_id], item)
            register_keys(kept[existing_id], existing_id, lookup)
        else:
            pid = item["id"]
            kept[pid] = item
            register_keys(item, pid, lookup)
    return list(kept.values())


def main() -> None:
    base = json.loads(MANUAL_PATH.read_text(encoding="utf-8"))
    merged_by_id = {}
    lookup = {}

    # 1. Load manual_publications.json first as authoritative curated baseline
    for paper in base.get("papers", []):
        if is_excluded_work(paper):
            continue
        pid = paper["id"]
        merged_by_id[pid] = paper
        register_keys(paper, pid, lookup)

    # 2. Fetch live arXiv first, then ORCID — duplicates merge into original and are dropped
    for incoming in fetch_arxiv_papers() + fetch_orcid_works():
        if is_excluded_work(incoming):
            continue
        existing_id = find_existing_id(incoming, lookup)
        if existing_id:
            merge_into_original(merged_by_id[existing_id], incoming)
            register_keys(merged_by_id[existing_id], existing_id, lookup)
        else:
            pid = incoming["id"]
            merged_by_id[pid] = incoming
            register_keys(incoming, pid, lookup)

    deduped = deduplicate_papers(list(merged_by_id.values()))

    # 3. Attach OpenAlex citation counts across title, prefix, DOI, and arXiv ID keys
    openalex_map = fetch_openalex_citations()
    total_citations = 0
    for paper in deduped:
        nt = norm_title(paper["title"])
        pk = title_prefix_key(paper["title"])
        doi_key = f"doi:{norm_doi(paper.get('doi', ''))}" if paper.get("doi") else ""
        ax_id = extract_arxiv_id(paper.get("id", "")) or extract_arxiv_id(paper.get("doi", ""))
        c = max(
            int(paper.get("citationCount") or 0),
            openalex_map.get(nt, 0),
            openalex_map.get(f"prefix:{pk}", 0) if pk else 0,
            openalex_map.get(doi_key, 0) if doi_key else 0,
            openalex_map.get(f"arxiv:{ax_id}", 0) if ax_id else 0,
        )
        paper["citationCount"] = c
        total_citations += c

    papers_sorted = sorted(
        deduped,
        key=lambda p: (p.get("date", "0000-00-00"), p.get("id", "")),
        reverse=True,
    )

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    existing_out = None
    if OUT_PUBS_PATH.exists():
        try:
            existing_out = json.loads(OUT_PUBS_PATH.read_text(encoding="utf-8"))
        except Exception:
            existing_out = None

    same_content = (
        existing_out is not None
        and existing_out.get("papers") == papers_sorted
        and existing_out.get("totalCitations") == total_citations
    )
    last_synced = existing_out.get("lastSynced", today) if same_content else today

    output = {
        "schemaVersion": 2,
        "lastSynced": last_synced,
        "sources": ["arXiv", "alphaXiv", "ORCID", "OpenAlex"],
        "orcid": ORCID_ID,
        "totalCitations": total_citations,
        "citationSource": "OpenAlex (auto-updated weekly)",
        "papers": papers_sorted,
    }

    OUT_PUBS_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_llms_txt(output)
    if not same_content:
        write_sitemap(today)

    print(f"Synced {len(papers_sorted)} unique publications (OpenAlex total citations: {total_citations}).")


if __name__ == "__main__":
    main()
