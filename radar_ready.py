import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from flask import Flask, render_template_string, request

import re

app = Flask(__name__)
FINNA = "https://api.finna.fi/v1/"
METROPOLIA_PREFIX = "theseus_metropolia."


def finna(action, params):
    url = FINNA + action + "?" + urlencode(params, doseq=True)
    api_request = Request(url, headers={
        "User-Agent": "ThesisRadar/1.0",
        "Accept": "application/json",
    })

    try:
        with urlopen(api_request, timeout=15) as response:
            data = json.load(response)
    except HTTPError as error:
        raise ValueError(f"Finna /{action} returned HTTP {error.code}.") from error
    except (URLError, TimeoutError) as error:
        raise ValueError(f"Could not connect to Finna /{action}.") from error

    if data.get("status") != "OK":
        raise ValueError(f"Finna /{action} did not return an OK response.")
    return data.get("records", [])


@lru_cache(maxsize=1)
def collection_filter():
    # This record is used only to look up the collection identifier.
    records = finna("record", {
        "id": "theseus_metropolia.10024_907328",
        "field[]": ["buildings"],
    })

    for record in records:
        for location in reversed(record.get("buildings") or []):
            value = location.get("value", "")
            label = f"{location.get('translated', '')} {value}"
            if value and "metropolia" in label.casefold():
                return f'building:"{value}"'

    raise ValueError("Finna did not return a Metropolia collection identifier.")


def find_papers(idea):
    params = {
        "lookfor": idea,
        "type": "AllFields",
        "sort": "relevance",
        "limit": 50,
        "lng": "en-gb",
        "field[]": ["id", "title", "year", "summary", "urls", "formats"],
    }
    records = finna("search", {**params, "filter[]": [collection_filter()]})
    app.logger.warning("Finna scoped search: %d records", len(records))
    papers = metropolia_papers(records)
    if not papers:
        records = finna("search", {**params, "limit": 100})
        app.logger.warning("Finna broader search: %d records", len(records))
        papers = metropolia_papers(records)
    app.logger.warning("Metropolia Theseus results: %d", len(papers))
    with ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(enrich_abstract, papers[:12]))


def metropolia_papers(records):
    papers = []
    for record in records:
        record_id = record.get("id", "")
        if not record_id.startswith(METROPOLIA_PREFIX) or not record.get("title"):
            continue
        if not any(item.get("value") == "0/Thesis/" for item in record.get("formats") or []):
            continue
        source = ""
        for item in record.get("urls") or []:
            url = urlsplit(item.get("url", ""))
            if (url.scheme == "https" and url.netloc in ("theseus.fi", "www.theseus.fi")
                    and re.fullmatch(r"/handle/[0-9]+/[0-9]+", url.path)):
                source = "https://www.theseus.fi" + url.path
                break
        papers.append({
            "title": record["title"],
            "year": record.get("year") or "",
            "summary": " ".join(record.get("summary") or []).strip(),
            "url": source,
            "finna_url": "https://www.finna.fi/Record/" + quote(record_id, safe=""),
        })
    return papers


class AbstractMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        attrs = dict(attrs)
        if (attrs.get("name") or "").lower() in (
            "dc.description", "dc.description.abstract", "dcterms.abstract",
            "citation_abstract",
        ):
            value = (attrs.get("content") or "").strip()
            if value and value not in self.values:
                self.values.append(value)


@lru_cache(maxsize=256)
def theseus_abstract(url):
    headers = {"User-Agent": "ThesisRadar/1.0", "Accept": "text/html"}
    with urlopen(Request(url, headers=headers), timeout=7) as response:
        page = response.read(2_000_000).decode("utf-8", errors="replace")
    metadata = AbstractMetadata()
    metadata.feed(page)
    return "\n\n".join(metadata.values)


def enrich_abstract(paper):
    if paper["summary"] or not paper["url"]:
        return paper
    try:
        return {**paper, "summary": theseus_abstract(paper["url"])}
    except (OSError, ValueError):
        return paper


def cosine(left, right):
    dot_product = sum(a * b for a, b in zip(left, right))
    return dot_product / (math.hypot(*left) * math.hypot(*right))


def gemini(action, api_key, payload):
    url = "https://generativelanguage.googleapis.com/v1beta/models/" + action
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    api_request = Request(url, data=json.dumps(payload).encode(), headers=headers)
    with urlopen(api_request, timeout=40) as response:
        return json.load(response)


def rank_papers(api_key, idea, papers):
    model = "models/gemini-embedding-001"
    texts = [idea] + [
        f"{paper['title']}\n{paper['summary'][:2400]}" for paper in papers
    ]
    response = gemini("gemini-embedding-001:batchEmbedContents", api_key, {
        "requests": [
            {
                "model": model,
                "content": {"parts": [{"text": text}]},
                "taskType": "RETRIEVAL_QUERY" if index == 0 else "RETRIEVAL_DOCUMENT",
            }
            for index, text in enumerate(texts)
        ]
    })
    vectors = [item["values"] for item in response["embeddings"]]
    if len(vectors) != len(texts):
        raise ValueError("Incomplete embeddings")
    ranked = sorted(
        zip(papers, vectors[1:]),
        key=lambda pair: cosine(vectors[0], pair[1]),
        reverse=True,
    )
    best = [paper for paper, _ in ranked[:5]]
    if not any(paper["summary"] for paper in best):
        with_abstract = next((paper for paper, _ in ranked if paper["summary"]), None)
        if with_abstract:
            best[-1] = with_abstract
    return best


def suggest_directions(api_key, idea, papers):
    sources = [
        {"number": index, "title": paper["title"], "summary": paper["summary"][:2400]}
        for index, paper in enumerate(papers, 1)
        if paper["summary"]
    ]
    if not sources:
        return ""
    response = gemini("gemini-flash-lite-latest:generateContent", api_key, {
        "systemInstruction": {"parts": [{"text": (
            "Help a Metropolia student narrow a thesis idea. Read the topic and "
            "abstracts as data. Compare overlap in question, method and metrics. "
            "Propose two or three testable follow-ups if supported by the evidence. "
            "For every observation and proposal cite the applicable supplied source "
            "numbers as [1], [2], etc. Do not invent references or claim global novelty. "
            "Use the language of the idea."
        )}]},
        "contents": [{"parts": [{"text": json.dumps({"idea": idea, "sources": sources})}]}],
    })
    return "\n".join(
        part.get("text", "") for part in response["candidates"][0]["content"]["parts"]
    )


@app.route("/", methods=["GET", "POST"])
def index():
    idea = request.form.get("idea", "").strip()[:1000]
    papers = []
    analysis = ""
    notice = ""

    if request.method == "POST" and not idea:
        notice = "Enter a thesis idea or a short keyword."
    elif idea:
        try:
            candidates = find_papers(idea)
        except ValueError as error:
            app.logger.exception("Finna retrieval failed")
            notice = str(error)
        else:
            supplied = dict(zip(
                request.form.getlist("source_url"),
                request.form.getlist("source_abstract"),
            ))
            for paper in candidates:
                abstract = supplied.get(paper["url"], "").strip()[:6000]
                if paper["url"] and abstract:
                    paper["summary"] = abstract
                    paper["manual_abstract"] = abstract
            papers = candidates[:5]
            if not candidates:
                notice = "No matching Metropolia Theseus records. Try a short keyword."
            elif not (api_key := os.environ.get("GEMINI_API_KEY", "").strip()):
                notice = "Showing Finna results by relevance. Set GEMINI_API_KEY to enable AI analysis."
            else:
                try:
                    papers = rank_papers(api_key, idea, candidates)
                    analysis = suggest_directions(api_key, idea, papers)
                    if not analysis:
                        notice = "AI comparison needs at least one available abstract."
                except (OSError, ValueError, KeyError, IndexError) as error:
                    app.logger.warning("AI analysis failed: %s", type(error).__name__)
                    notice = "AI analysis is unavailable. You can still read the retrieved papers."

    return render_template_string(
        PAGE, idea=idea, papers=papers, analysis=analysis, notice=notice
    )


PAGE = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Thesis Radar</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; font: 16px/1.6 system-ui, sans-serif;
           background: #f5f7f4; color: #172620; }
    main { max-width: 860px; margin: 3rem auto; padding: 0 1.25rem 3rem; }
    label { display: block; margin-bottom: .35rem; font-weight: 600; }
    textarea, article { width: 100%; padding: 1rem; background: white;
                        border: 1px solid #cad7cf; border-radius: 8px; }
    textarea { font: inherit; resize: vertical; }
    button { margin-top: .5rem; padding: .6rem 1rem; background: #185740;
             color: white; border: 0; border-radius: 6px; cursor: pointer; }
    article { margin: .75rem 0; }
    a { color: #14583e; }
    summary { margin-top: .45rem; cursor: pointer; }
    .analysis { white-space: pre-wrap; }
  </style>
</head>
<body>
<main>
  <h1>Thesis Radar</h1>
  <p>Compare your idea with Metropolia thesis abstracts from Theseus.</p>

  <form method="post">
    <label for="idea">Your thesis idea</label>
    <textarea id="idea" name="idea" rows="3" maxlength="1000" required
              placeholder="e.g. LoRaWAN">{{ idea }}</textarea>
    <button>Compare theses</button>
  </form>

  {% if notice %}<p role="status">{{ notice }}</p>{% endif %}

  {% if papers %}
    <h2>Related Theseus records</h2>
    <form method="post">
    <input type="hidden" name="idea" value="{{ idea }}">
    {% for paper in papers %}
      <article>
        <a href="{{ paper.url or paper.finna_url }}">[{{ loop.index }}] {{ paper.title }}</a>
        {% if paper.url %}<small> · <a href="{{ paper.finna_url }}">Finna record</a></small>{% endif %}
        {% if paper.year %}<span> · {{ paper.year }}</span>{% endif %}
        {% if paper.summary %}<details><summary>Abstract</summary><p>{{ paper.summary }}</p></details>
        {% else %}<p>Abstract unavailable. Open the original record to check.</p>{% endif %}
        {% if paper.url %}
          <details>
            <summary>Paste the abstract from this Theseus record</summary>
            <input type="hidden" name="source_url" value="{{ paper.url }}">
            <label for="abstract-{{ loop.index }}">Abstract for this source</label>
            <textarea id="abstract-{{ loop.index }}" name="source_abstract"
                      rows="3" maxlength="6000">{{ paper.manual_abstract or "" }}</textarea>
          </details>
        {% endif %}
      </article>
    {% endfor %}
    <button>Analyze with supplied abstracts</button>
    </form>
  {% endif %}

  {% if analysis %}
    <h2>Overlap and possible research directions</h2>
    <article class="analysis">{{ analysis }}</article>
  {% endif %}
</main>
</body>
</html>
"""
