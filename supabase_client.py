
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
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
            body = json.dumps(data).encode("utf-8")
            headers["Prefer"] = "return=representation"

        req = Request(url, data=body, headers=headers, method=method)

        try:
            with urlopen(req, timeout=20) as response:
                content = response.read().decode("utf-8")
                return json.loads(content) if content else None

        except HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"Supabase HTTP {error.code}: {details}"
            ) from error

        except URLError as error:
            raise RuntimeError(
                f"Falha de conexão: {error.reason}"
            ) from error

    def test_connection(self):
        self.request("knowledge_sources?select=id&limit=1")
        return True


if __name__ == "__main__":
    print("Conectando Sol AI ao Supabase...")

    try:
        db = SolKnowledge()
        db.test_connection()

        print("Conexão estabelecida!")
        print("Banco: Sol AI Knowledge")
        print("Tabelas acessíveis!")

    except Exception as error:
        print(f"Falha: {error}")
