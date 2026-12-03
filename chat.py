
from pathlib import Path
import torch
import torch.nn as nn
from torch.nn import functional as F
from user_learning import UserLearning, handle_learning_command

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
