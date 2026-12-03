
from pathlib import Path
import subprocess
import sys
import torch
import torch.nn as nn
from torch.nn import functional as F
from user_learning import UserLearning, handle_learning_command
from supabase_client import SolKnowledge

learner = UserLearning()

# ============================================================
# SOL AI — SOL NANO A INTERNET EDITION
# Chat Engine v3
# ============================================================

BASE = Path(__file__).resolve().parent
CHECKPOINT = BASE / "models" / "sol-nano-a-ie-v5.pt"

DEVICE = "cpu"

TEMPERATURE = 0.8
MAX_NEW_TOKENS = 250
TOP_K = 20

torch.set_num_threads(2)

if not CHECKPOINT.exists():
    raise FileNotFoundError(
        "Modelo Internet Edition não encontrado! "
        "Execute train.py primeiro."
    )

print("Carregando Sol Nano A — Internet Edition...")

checkpoint = torch.load(
    CHECKPOINT,
    map_location=DEVICE,
    weights_only=False
)

chars = checkpoint["chars"]
config = checkpoint["config"]
vocab_size = checkpoint["vocab_size"]

EMBEDDING_SIZE = config["embedding"]
NUM_HEADS = config["heads"]
NUM_LAYERS = config["layers"]
BLOCK_SIZE = config["block"]

stoi = {ch: i for i, ch in enumerate(chars)}
itos = {i: ch for i, ch in enumerate(chars)}


# ============================================================
# ARQUITETURA
# Compatível com Training Engine v3
# ============================================================

class Attention(nn.Module):
    def __init__(self):
        super().__init__()

        self.qkv = nn.Linear(
            EMBEDDING_SIZE,
            3 * EMBEDDING_SIZE
        )

        self.proj = nn.Linear(
            EMBEDDING_SIZE,
            EMBEDDING_SIZE
        )

    def forward(self, x):
        B, T, C = x.shape

        q, k, v = self.qkv(x).split(C, dim=2)

        head_size = C // NUM_HEADS

        q = q.view(
            B, T, NUM_HEADS, head_size
        ).transpose(1, 2)

        k = k.view(
            B, T, NUM_HEADS, head_size
        ).transpose(1, 2)

        v = v.view(
            B, T, NUM_HEADS, head_size
        ).transpose(1, 2)

        out = F.scaled_dot_product_attention(
            q, k, v,
            is_causal=True
        )

        out = out.transpose(1, 2).contiguous().view(B, T, C)

        return self.proj(out)


class FeedForward(nn.Module):
    def __init__(self):
        super().__init__()

        self.net = nn.Sequential(
            nn.Linear(EMBEDDING_SIZE, 4 * EMBEDDING_SIZE),
            nn.GELU(),
            nn.Linear(4 * EMBEDDING_SIZE, EMBEDDING_SIZE),
            nn.Dropout(0.1)
        )

    def forward(self, x):
        return self.net(x)


class Block(nn.Module):
    def __init__(self):
        super().__init__()

        self.ln1 = nn.LayerNorm(EMBEDDING_SIZE)
        self.attention = Attention()
        self.ln2 = nn.LayerNorm(EMBEDDING_SIZE)
        self.ffwd = FeedForward()

    def forward(self, x):
        x = x + self.attention(self.ln1(x))
        x = x + self.ffwd(self.ln2(x))
        return x


class SolAI(nn.Module):
    def __init__(self):
        super().__init__()

        self.token_embedding = nn.Embedding(
            vocab_size, EMBEDDING_SIZE
        )

        self.position_embedding = nn.Embedding(
            BLOCK_SIZE, EMBEDDING_SIZE
        )

        self.blocks = nn.Sequential(
            *[Block() for _ in range(NUM_LAYERS)]
        )

        self.ln_f = nn.LayerNorm(EMBEDDING_SIZE)

        self.lm_head = nn.Linear(
            EMBEDDING_SIZE, vocab_size
        )

    def forward(self, idx):
        B, T = idx.shape

        tok = self.token_embedding(idx)

        pos = self.position_embedding(
            torch.arange(T, device=DEVICE)
        )

        x = tok + pos
        x = self.blocks(x)
        x = self.ln_f(x)

        return self.lm_head(x)


# ============================================================
# CARREGAMENTO
# ============================================================

model = SolAI().to(DEVICE)
model.load_state_dict(checkpoint["model"])
model.eval()

print("\nSol Nano A — Internet Edition carregada!")
print(f"Versão: {checkpoint.get('version', 'SN-A-IE')}")
print(f"Passo: {checkpoint.get('completed_steps', checkpoint.get('step', 0))}")
print(f"Loss de validação: {checkpoint['best_val_loss']:.4f}")
print(f"Vocabulário: {vocab_size} caracteres")


# ============================================================
# TOKENIZER
# ============================================================

def encode(text):
    unknown = [ch for ch in text if ch not in stoi]

    if unknown:
        print(
            f"[Aviso] {len(unknown)} caractere(s) "
            "não estão no vocabulário."
        )

    return [stoi[ch] for ch in text if ch in stoi]


def decode(tokens):
    return "".join(itos[int(token)] for token in tokens)


# ============================================================
# GERAÇÃO
# ============================================================

@torch.no_grad()
def generate(prompt, max_new_tokens=MAX_NEW_TOKENS):
    tokens = encode(prompt)

    if not tokens:
        tokens = encode("Sol")

    if not tokens:
        return "Não consegui processar essa mensagem."

    idx = torch.tensor(
        [tokens],
        dtype=torch.long,
        device=DEVICE
    )

    generated = []

    for _ in range(max_new_tokens):
        context = idx[:, -BLOCK_SIZE:]

        logits = model(context)
        logits = logits[:, -1, :] / max(TEMPERATURE, 0.05)

        if TOP_K > 0:
            k = min(TOP_K, logits.size(-1))
            values, _ = torch.topk(logits, k)
            threshold = values[:, [-1]]
            logits[logits < threshold] = float("-inf")

        probabilities = F.softmax(logits, dim=-1)

        next_token = torch.multinomial(
            probabilities,
            num_samples=1
        )

        idx = torch.cat((idx, next_token), dim=1)

        generated.append(next_token.item())

        if len(generated) >= 2:
            recent = decode(generated[-2:])

            if recent.endswith("\n\n"):
                break

    return decode(generated)



# ============================================================
# PESQUISA NA NUVEM — SUPABASE
# ============================================================

def start_cloud_research(topic):
    topic = topic.strip()
    if not topic:
        return "Use: /ensinar pesquisar: assunto"
    if len(topic) > 300:
        return "O assunto pode ter no máximo 300 caracteres."

    try:
        db = SolKnowledge()
        job = db.create_research_job(topic, pages=5)
        if not job:
            return "Não consegui criar a tarefa no Supabase."

        log_dir = BASE / "data" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = (log_dir / f"research-{job['id']}.log").open("a", encoding="utf-8")

        try:
            subprocess.Popen(
                [
                    sys.executable,
                    str(BASE / "sol_internet.py"),
                    "--job-id", str(job["id"]),
                    "--pages", "5"
                ],
                cwd=BASE,
                stdin=subprocess.DEVNULL,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=True
            )
        finally:
            log_file.close()

        return (
            f"Pesquisa iniciada!\nAssunto: {topic}\n"
            f"ID: {job['id']}\n"
            "Vou guardar os documentos diretamente no Supabase. "
            "Use /ensinar status para acompanhar."
        )
    except Exception as error:
        return f"Não consegui iniciar a pesquisa: {error}"


def handle_cloud_learning_command(text):
    command = text.strip()
    lower = command.lower()

    if lower == "/ensinar ajuda":
        return True, (
            "COMANDOS DE APRENDIZADO NA NUVEM\\n"
            "/ensinar pesquisar: assunto — inicia uma pesquisa (5 páginas)\\n"
            "/ensinar status — mostra o andamento das pesquisas\\n"
            "/ensinar fontes — lista as fontes cadastradas\\n"
            "/ensinar pausar — pausa a pesquisa ativa\\n"
            "/ensinar continuar — retoma uma pesquisa pausada"
        )

    if lower.startswith("/ensinar pesquisar:"):
        topic = command.split(":", 1)[1].strip()
        return True, start_cloud_research(topic)

    if lower == "/ensinar status":
        try:
            jobs = SolKnowledge().latest_jobs()
            if not jobs:
                return True, "Ainda não há pesquisas registradas."
            lines = ["PESQUISAS DA SOL — SUPABASE"]
            for job in jobs:
                query = job.get("query") or "(sem assunto)"
                lines.append(
                    f"\n[{job['status'].upper()}] {query}\n"
                    f"ID: {job['id']}\n"
                    f"Artigos: {job['pages_fetched']}/{job['pages_discovered']} | "
                    f"Documentos novos: {job['documents_saved']} | "
                    f"Trechos: {job['chunks_saved']}"
                )
                if job.get("error_message"):
                    lines.append(f"Erro: {job['error_message']}")
            return True, "\n".join(lines)
        except Exception as error:
            return True, f"Erro ao consultar pesquisas: {error}"

    if lower == "/ensinar fontes":
        try:
            sources = SolKnowledge().list_sources()
            if not sources:
                return True, "Ainda não há fontes cadastradas."
            lines = ["FONTES CADASTRADAS"]
            for source in sources:
                state = "ativa" if source["enabled"] else "desativada"
                lines.append(
                    f"\n• {source['name']} ({source.get('domain') or 'sem domínio'})"
                    f"\n  Política: {source['crawl_policy']} | {state}"
                )
            return True, "\n".join(lines)
        except Exception as error:
            return True, f"Erro ao listar fontes: {error}"

    if lower == "/ensinar pausar":
        try:
            db = SolKnowledge()
            jobs = db.latest_jobs(limit=20)
            job = next((item for item in jobs if item["status"] in ("running", "queued")), None)
            if not job:
                return True, "Não encontrei nenhuma pesquisa ativa para pausar."
            db.update_job(job["id"], status="paused")
            return True, f"Pesquisa pausada: {job.get('query') or job['id']}"
        except Exception as error:
            return True, f"Não consegui pausar: {error}"

    if lower == "/ensinar continuar":
        try:
            db = SolKnowledge()
            jobs = db.latest_jobs(limit=20)
            job = next((item for item in jobs if item["status"] == "paused"), None)
            if not job:
                return True, "Não encontrei pesquisa pausada."
            db.update_job(job["id"], status="running")
            return True, f"Pesquisa retomada: {job.get('query') or job['id']}"
        except Exception as error:
            return True, f"Não consegui retomar: {error}"

    return False, None

# ============================================================
# CHAT
# ============================================================

history = []

print("\n" + "=" * 48)
print("☀️ SOL AI — SOL NANO A INTERNET EDITION")
print("Digite 'sair' para fechar.")
print("Digite '/limpar' para limpar o histórico.")
print("=" * 48)

while True:
    try:
        user_input = input("\nVocê: ").strip()

        if not user_input:
            continue

        if user_input.lower() in ["sair", "exit", "quit"]:
            print("\nSol AI: Até mais! ☀️")
            break

        if user_input.lower() == "/limpar":
            history.clear()
            print("Histórico limpo!")
            continue
        
        recognized, message = handle_cloud_learning_command(user_input)
        if recognized:
            if message:
                print("\nSol AI:", message)
            continue

        recognized, message = handle_learning_command(user_input, learner)

        if recognized:
            if message:
                print("\nSol AI:", message)
            continue

        memory = learner.answer(user_input)

        if memory:
            print("\nSol AI:", memory["answer"])
            continue

        print("\nSol AI está pensando...\n")

        history.append(user_input)
        prompt = "\n".join(history[-3:])

        response = generate(prompt)

        print("Sol AI:", response)

    except KeyboardInterrupt:
        print("\n\nSol AI encerrada.")
        break
