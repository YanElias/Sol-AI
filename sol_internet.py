from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import argparse
import hashlib
import json
import re
import sys
import time

from supabase_client import SolKnowledge

API = "https://pt.wikipedia.org/w/api.php"
USER_AGENT = "SolAI-Research/2.0 (educational project; https://github.com/YanElias/Sol-AI)"
DELAY = 1.5
RETRIES = 4
CHUNK_SIZE = 2200
CHUNK_OVERLAP = 200


def clean_text(value):
    value = value.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"\[[0-9]+\]", "", value)
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def api_request(params):
    params = dict(params)
    params.update({"format": "json", "maxlag": "5"})
    request = Request(
        API + "?" + urlencode(params),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    for attempt in range(RETRIES):
        try:
            with urlopen(request, timeout=30) as response:
                data = json.loads(response.read().decode("utf-8"))
            time.sleep(DELAY)
            return data
        except HTTPError as error:
            if error.code not in (429, 503):
                raise
            wait = error.headers.get("Retry-After")
            time.sleep(float(wait) if wait else 4 * (attempt + 1))
        except (URLError, TimeoutError):
            time.sleep(3 * (attempt + 1))
    raise RuntimeError("A API da Wikipédia não respondeu após várias tentativas.")


def split_chunks(text):
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        if end < len(text):
            boundary = text.rfind("\n", start + CHUNK_SIZE // 2, end)
            if boundary > start:
                end = boundary
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - CHUNK_OVERLAP, start + 1)
    return chunks


def search_titles(topic, limit):
    result = api_request({
        "action": "query", "list": "search", "srsearch": topic,
        "srnamespace": 0, "srlimit": min(limit, 50), "utf8": 1
    })
    return [item["title"] for item in result.get("query", {}).get("search", [])]


def fetch_pages(titles):
    if not titles:
        return []
    result = api_request({
        "action": "query", "prop": "extracts|info",
        "explaintext": 1, "exchars": 18000, "inprop": "url",
        "redirects": 1, "titles": "|".join(titles)
    })
    pages = result.get("query", {}).get("pages", {})
    return list(pages.values()) if isinstance(pages, dict) else pages


def wait_while_paused(db, job_id):
    while True:
        job = db.get_job(job_id)
        if not job or job["status"] in ("cancelled", "failed"):
            return False
        if job["status"] != "paused":
            return True
        print("Pesquisa pausada; aguardando retomada...", flush=True)
        time.sleep(5)


def run_research(job_id, pages_per_topic):
    db = SolKnowledge()
    job = db.get_job(job_id)
    if not job:
        raise RuntimeError("Job não encontrado no Supabase.")
    topic = (job.get("query") or "").strip()
    if not topic:
        raise RuntimeError("A pesquisa está sem assunto.")

    if not wait_while_paused(db, job_id):
        return
    db.update_job(job_id, status="running",
                  started_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  error_message=None)

    discovered = fetched = documents = chunks_saved = 0

    try:
        source_id = db.get_or_create_wikipedia_source()
        print(f"Pesquisando: {topic}", flush=True)
        titles = search_titles(topic, pages_per_topic)
        discovered = len(titles)
        db.update_job(job_id, pages_discovered=discovered)

        for offset in range(0, len(titles), 5):
            if not wait_while_paused(db, job_id):
                return
            for page in fetch_pages(titles[offset:offset + 5]):
                if not wait_while_paused(db, job_id):
                    return
                title = page.get("title", "Sem título")
                content = clean_text(page.get("extract", ""))
                page_url = page.get("fullurl") or (
                    "https://pt.wikipedia.org/wiki/" + quote(title.replace(" ", "_"))
                )
                if len(content) < 400:
                    continue

                fetched += 1
                digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
                if not db.document_exists(digest):
                    metadata = {
                        "source_name": "Wikipédia em português",
                        "license": "CC BY-SA 4.0; confira atribuição na página original",
                        "attribution_url": page_url,
                        "retrieved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "collection_engine": "Sol Internet Learning Engine 2.0"
                    }
                    saved = db.save_document(
                        source_id, page_url, title, content, digest, metadata
                    )
                    if saved:
                        documents += 1
                        chunks_saved += db.save_chunks(
                            saved["id"], split_chunks(content)
                        )
                    print(f"Salvo na nuvem: {title}", flush=True)
                else:
                    print(f"Duplicado ignorado: {title}", flush=True)

                db.update_job(
                    job_id, pages_fetched=fetched,
                    documents_saved=documents, chunks_saved=chunks_saved
                )

        db.update_job(
            job_id, status="completed", pages_discovered=discovered,
            pages_fetched=fetched, documents_saved=documents,
            chunks_saved=chunks_saved,
            finished_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        )
        print("Pesquisa concluída.", flush=True)
    except Exception as error:
        db.update_job(
            job_id, status="failed", pages_discovered=discovered,
            pages_fetched=fetched, documents_saved=documents,
            chunks_saved=chunks_saved, error_message=str(error)[:2000],
            finished_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        )
        raise


def main():
    parser = argparse.ArgumentParser(description="Sol Internet Learning Engine 2.0")
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--pages", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.pages <= 50:
        parser.error("--pages deve ficar entre 1 e 50.")
    run_research(args.job_id, args.pages)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Worker interrompido.", file=sys.stderr)
        raise SystemExit(130)
    except Exception as error:
        print(f"Falha na pesquisa: {error}", file=sys.stderr)
        raise SystemExit(1)
