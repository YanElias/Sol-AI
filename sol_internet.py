
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode, quote
from urllib.error import HTTPError, URLError
import argparse
import json
import re
import time
import unicodedata

# ============================================================
# SOL INTERNET LEARNING ENGINE — SILE 1.0
# Fonte inicial: Wikipédia em português
# ============================================================

BASE = Path(__file__).resolve().parent
RAW = BASE / "data" / "raw" / "internet" / "wikipedia"

API = "https://pt.wikipedia.org/w/api.php"

USER_AGENT = (
    "SolAI-SILE/1.0 "
    "(https://github.com/YanElias; educational project)"
)

DEFAULT_TOPICS = [
    "língua portuguesa",
    "programação Python",
    "matemática",
    "astronomia",
    "biologia",
    "história do Brasil",
    "geografia",
    "física"
]

DELAY = 2.0
MAX_RETRIES = 4


def clean_text(text):
    text = text.replace("\ufeff", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\[[0-9]+\]", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def slugify(text):
    text = unicodedata.normalize("NFKD", text)
    text = "".join(
        char for char in text
        if not unicodedata.combining(char)
    )
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text)
    return text.strip("-").lower()[:100]


def api_request(params):
    params = dict(params)
    params["format"] = "json"
    params["maxlag"] = "5"

    url = API + "?" + urlencode(params)

    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json"
        }
    )

    for attempt in range(MAX_RETRIES):
        try:
            with urlopen(request, timeout=30) as response:
                data = json.loads(response.read().decode("utf-8"))

            time.sleep(DELAY)
            return data

        except HTTPError as error:
            wait = error.headers.get("Retry-After")

            if error.code not in (429, 503):
                raise

            seconds = float(wait) if wait else 5 * (attempt + 1)

            print(f"Servidor pediu pausa: {seconds:.0f}s")
            time.sleep(seconds)

        except (URLError, TimeoutError) as error:
            print(f"Erro de conexão: {error}")
            time.sleep(5 * (attempt + 1))

    raise RuntimeError("Não foi possível acessar a API.")


def search_articles(topic, limit):
    print(f"\n🔎 Pesquisando: {topic}")

    result = api_request({
        "action": "query",
        "list": "search",
        "srsearch": topic,
        "srnamespace": 0,
        "srlimit": min(limit, 50),
        "utf8": 1
    })

    return [
        item["title"]
        for item in result.get("query", {}).get("search", [])
    ]


def download_articles(titles):
    if not titles:
        return []

    result = api_request({
        "action": "query",
        "prop": "extracts",
        "explaintext": 1,
        "exchars": 12000,
        "redirects": 1,
        "titles": "|".join(titles)
    })

    pages = result.get("query", {}).get("pages", {})
    if isinstance(pages, dict):
        pages = list(pages.values())

    return pages


def save_article(page):
    title = page.get("title", "sem-titulo")
    content = clean_text(page.get("extract", ""))

    if len(content) < 500:
        print(f"  Ignorado (texto curto): {title}")
        return False

    RAW.mkdir(parents=True, exist_ok=True)

    filename = slugify(title) or "artigo"
    text_path = RAW / f"{filename}.txt"
    metadata_path = RAW / f"{filename}.source.json"

    url = (
        "https://pt.wikipedia.org/wiki/"
        + quote(title.replace(" ", "_"))
    )

    text_path.write_text(content, encoding="utf-8")

    metadata = {
        "title": title,
        "url": url,
        "source": "Wikipédia em português",
        "license": "CC BY-SA 4.0 / termos aplicáveis à página",
        "retrieved_at": time.strftime(
            "%Y-%m-%dT%H:%M:%S%z"
        ),
        "attribution": (
            "Consulte a página original para autores, "
            "histórico e condições de reutilização."
        )
    }

    metadata_path.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print(f"  ✓ {title} ({len(content):,} caracteres)")
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Sol Internet Learning Engine"
    )

    parser.add_argument(
        "--pages",
        type=int,
        default=5,
        help="Quantidade máxima de artigos por assunto"
    )

    parser.add_argument(
        "--query",
        action="append",
        help="Assunto adicional para pesquisar"
    )

    args = parser.parse_args()

    if args.pages < 1 or args.pages > 50:
        parser.error("--pages precisa estar entre 1 e 50")

    topics = args.query if args.query else DEFAULT_TOPICS

    RAW.mkdir(parents=True, exist_ok=True)

    print("☀️ SOL INTERNET LEARNING ENGINE 1.0")
    print("=" * 45)
    print(f"Assuntos: {len(topics)}")
    print(f"Máximo de artigos por assunto: {args.pages}")
    print(f"Destino: {RAW}")
    print("=" * 45)

    downloaded = 0
    failed = 0

    for topic in topics:
        try:
            titles = search_articles(topic, args.pages)

            print(f"Artigos encontrados: {len(titles)}")

            # Consultas em pequenos grupos.
            for start in range(0, len(titles), 5):
                batch = titles[start:start + 5]
                pages = download_articles(batch)

                for page in pages:
                    try:
                        if save_article(page):
                            downloaded += 1
                    except Exception as error:
                        print(f"  Erro salvando artigo: {error}")
                        failed += 1

        except Exception as error:
            print(f"Erro no assunto '{topic}': {error}")
            failed += 1

    print("\n" + "=" * 45)
    print("COLETA CONCLUÍDA!")
    print(f"Artigos salvos: {downloaded}")
    print(f"Erros: {failed}")
    print(f"Arquivos em: {RAW}")
    print("=" * 45)

    print("\nAgora execute:")
    print("python prepare_corpus.py")


if __name__ == "__main__":
    main()
