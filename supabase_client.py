from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import quote
import json

BASE = Path(__file__).resolve().parent
ENV_FILE = BASE / ".env"


def load_env():
    if not ENV_FILE.exists():
        raise RuntimeError("Arquivo .env não encontrado!")
    values = {}
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


ENV = load_env()
SUPABASE_URL = ENV.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = ENV.get("SUPABASE_SECRET_KEY", "")

if not SUPABASE_URL.startswith("https://"):
    raise RuntimeError("SUPABASE_URL inválida!")
if not SUPABASE_KEY.startswith("sb_secret_"):
    raise RuntimeError("Use a Secret key do Supabase!")


class SolKnowledge:
    def __init__(self):
        self.url = SUPABASE_URL
        self.key = SUPABASE_KEY

    def request(self, endpoint, method="GET", data=None):
        url = f"{self.url}/rest/v1/{endpoint}"
        headers = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        body = None
        if data is not None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            headers["Prefer"] = "return=representation"
        req = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(req, timeout=30) as response:
                content = response.read().decode("utf-8")
                return json.loads(content) if content else None
        except HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Supabase HTTP {error.code}: {details}") from error
        except URLError as error:
            raise RuntimeError(f"Falha de conexão: {error.reason}") from error

    @staticmethod
    def _one(rows):
        return rows[0] if rows else None

    def test_connection(self):
        self.request("knowledge_sources?select=id&limit=1")
        return True

    def create_research_job(self, query, pages=5):
        rows = self.request(
            "learning_jobs",
            method="POST",
            data={
                "job_type": "research",
                "query": query,
                "status": "queued",
                "config": {"pages_per_topic": pages, "source": "pt.wikipedia.org"}
            }
        )
        return self._one(rows)

    def get_job(self, job_id):
        rows = self.request(
            f"learning_jobs?id=eq.{quote(str(job_id))}&select=*&limit=1"
        )
        return self._one(rows)

    def update_job(self, job_id, **fields):
        rows = self.request(
            f"learning_jobs?id=eq.{quote(str(job_id))}",
            method="PATCH",
            data=fields
        )
        return self._one(rows)

    def latest_jobs(self, limit=8):
        return self.request(
            f"learning_jobs?select=id,query,status,pages_discovered,pages_fetched,"
            f"documents_saved,chunks_saved,error_message,created_at,finished_at"
            f"&order=created_at.desc&limit={int(limit)}"
        ) or []

    def list_sources(self, limit=30):
        return self.request(
            f"knowledge_sources?select=name,domain,base_url,license,crawl_policy,enabled"
            f"&order=name.asc&limit={int(limit)}"
        ) or []

    def get_or_create_wikipedia_source(self):
        rows = self.request(
            "knowledge_sources?select=id&domain=eq.pt.wikipedia.org&limit=1"
        )
        if rows:
            return rows[0]["id"]
        rows = self.request(
            "knowledge_sources",
            method="POST",
            data={
                "name": "Wikipédia em português",
                "base_url": "https://pt.wikipedia.org/",
                "domain": "pt.wikipedia.org",
                "source_type": "website",
                "license": "CC BY-SA 4.0 (verificar atribuição e histórico da página)",
                "terms_url": "https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use",
                "crawl_policy": "allowed",
                "metadata": {"api": "MediaWiki Action API"}
            }
        )
        return self._one(rows)["id"]

    def document_exists(self, content_hash):
        rows = self.request(
            f"knowledge_documents?select=id&content_hash=eq.{quote(content_hash)}&limit=1"
        )
        return bool(rows)

    def save_document(self, source_id, url, title, content, content_hash, metadata):
        rows = self.request(
            "knowledge_documents",
            method="POST",
            data={
                "source_id": source_id,
                "canonical_url": url,
                "title": title,
                "raw_text": content,
                "content_hash": content_hash,
                "language": "pt",
                "content_type": "text/plain",
                "status": "collected",
                "metadata": metadata
            }
        )
        return self._one(rows)

    def save_chunks(self, document_id, chunks):
        import hashlib
        saved = 0
        for index, content in enumerate(chunks):
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
            try:
                self.request(
                    "knowledge_chunks",
                    method="POST",
                    data={
                        "document_id": document_id,
                        "chunk_index": index,
                        "content": content,
                        "token_count": len(content.split()),
                        "content_hash": digest,
                        "metadata": {"language": "pt"}
                    }
                )
                saved += 1
            except RuntimeError as error:
                if "23505" not in str(error) and "duplicate key" not in str(error).lower():
                    raise
        return saved


if __name__ == "__main__":
    print("Conectando Sol AI ao Supabase...")
    try:
        SolKnowledge().test_connection()
        print("Conexão estabelecida! Tabelas acessíveis.")
    except Exception as error:
        print(f"Falha: {error}")
