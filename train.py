
from pathlib import Path
import hashlib
import json
import math
import time

import torch
import torch.nn as nn
from torch.nn import functional as F


# ============================================================
# SOL AI — SOL NANO A IE v5
# ANTI-OVERFITTING TRAINING ENGINE
# ============================================================

BASE = Path(__file__).resolve().parent

TRAIN_FILE = BASE / "data" / "train.txt"
VAL_FILE = BASE / "data" / "validation.txt"

MODELS_DIR = BASE / "models"
MODELS_DIR.mkdir(parents=True, exist_ok=True)

BEST_CHECKPOINT = MODELS_DIR / "sol-nano-a-ie-v5.pt"
LATEST_CHECKPOINT = MODELS_DIR / "sol-nano-a-ie-v5-latest.pt"
HISTORY_FILE = MODELS_DIR / "sol-nano-a-ie-v5-history.jsonl"

OLD_CHECKPOINT = MODELS_DIR / "sol-nano-a-ie-v4.pt"

DEVICE = "cpu"

# Arquitetura
EMBEDDING = 128
HEADS = 4
LAYERS = 3
BLOCK_SIZE = 128

# Treinamento
BATCH_SIZE = 8
MAX_STEPS = 3000
EVAL_INTERVAL = 250
EVAL_ITERS = 30
PATIENCE = 5

LEARNING_RATE = 0.0001
MIN_LR = 0.00001
WEIGHT_DECAY = 0.05

DROPOUT = 0.25
GRAD_CLIP = 1.0

WARM_START = True
SEED = 42

torch.manual_seed(SEED)
torch.set_num_threads(2)


# ============================================================
# DADOS
# ============================================================

if not TRAIN_FILE.exists():
    raise FileNotFoundError(f"Arquivo não encontrado: {TRAIN_FILE}")

if not VAL_FILE.exists():
    raise FileNotFoundError(f"Arquivo não encontrado: {VAL_FILE}")

train_text = TRAIN_FILE.read_text(encoding="utf-8")
val_text = VAL_FILE.read_text(encoding="utf-8")

if len(train_text) <= BLOCK_SIZE:
    raise ValueError("O arquivo de treinamento é pequeno demais.")

if len(val_text) <= BLOCK_SIZE:
    raise ValueError("O arquivo de validação é pequeno demais.")

chars = sorted(set(train_text + val_text))
vocab_size = len(chars)

stoi = {ch: i for i, ch in enumerate(chars)}
itos = {i: ch for i, ch in enumerate(chars)}

train_data = torch.tensor(
    [stoi[c] for c in train_text],
    dtype=torch.long
)

val_data = torch.tensor(
    [stoi[c] for c in val_text],
    dtype=torch.long
)

fingerprint = hashlib.sha256(
    (train_text + "\0" + val_text).encode("utf-8")
).hexdigest()

print("=" * 60)
print("SOL NANO A IE v5")
print("=" * 60)
print(f"Dispositivo: {DEVICE}")
print(f"Caracteres: {vocab_size}")
print(f"Treino: {len(train_text):,}")
print(f"Validação: {len(val_text):,}")
print(f"Dropout: {DROPOUT}")
print(f"Learning rate: {LEARNING_RATE}")
print("=" * 60)


# ============================================================
# MODELO
# ============================================================

class Attention(nn.Module):
    def __init__(self):
        super().__init__()

        if EMBEDDING % HEADS != 0:
            raise ValueError("Embedding precisa ser divisível por heads.")

        self.head_size = EMBEDDING // HEADS

        self.qkv = nn.Linear(EMBEDDING, 3 * EMBEDDING)
        self.proj = nn.Linear(EMBEDDING, EMBEDDING)

        self.attention_dropout = nn.Dropout(DROPOUT)
        self.proj_dropout = nn.Dropout(DROPOUT)

    def forward(self, x):
        batch, seq_len, channels = x.shape

        qkv = self.qkv(x)

        q, k, v = qkv.split(EMBEDDING, dim=2)

        q = q.view(
            batch, seq_len, HEADS, self.head_size
        ).transpose(1, 2)

        k = k.view(
            batch, seq_len, HEADS, self.head_size
        ).transpose(1, 2)

        v = v.view(
            batch, seq_len, HEADS, self.head_size
        ).transpose(1, 2)

        y = F.scaled_dot_product_attention(
            q,
            k,
            v,
            dropout_p=DROPOUT if self.training else 0.0,
            is_causal=True
        )

        y = y.transpose(1, 2).contiguous()
        y = y.view(batch, seq_len, channels)

        return self.proj_dropout(self.proj(y))


class FeedForward(nn.Module):
    def __init__(self):
        super().__init__()

        self.net = nn.Sequential(
            nn.Linear(EMBEDDING, 4 * EMBEDDING),
            nn.GELU(),
            nn.Linear(4 * EMBEDDING, EMBEDDING),
            nn.Dropout(DROPOUT)
        )

    def forward(self, x):
        return self.net(x)


class Block(nn.Module):
    def __init__(self):
        super().__init__()

        self.ln1 = nn.LayerNorm(EMBEDDING)
        self.attention = Attention()

        self.ln2 = nn.LayerNorm(EMBEDDING)
        self.ffwd = FeedForward()

    def forward(self, x):
        x = x + self.attention(self.ln1(x))
        x = x + self.ffwd(self.ln2(x))
        return x


class SolAI(nn.Module):
    def __init__(self):
        super().__init__()

        self.token_embedding = nn.Embedding(
            vocab_size, EMBEDDING
        )

        self.position_embedding = nn.Embedding(
            BLOCK_SIZE, EMBEDDING
        )

        self.blocks = nn.Sequential(
            *[Block() for _ in range(LAYERS)]
        )

        self.ln_f = nn.LayerNorm(EMBEDDING)
        self.lm_head = nn.Linear(EMBEDDING, vocab_size)

    def forward(self, idx, targets=None):
        batch, seq_len = idx.shape

        token_emb = self.token_embedding(idx)

        positions = torch.arange(
            seq_len, device=idx.device
        )

        position_emb = self.position_embedding(positions)

        x = token_emb + position_emb
        x = self.blocks(x)
        x = self.ln_f(x)

        logits = self.lm_head(x)

        loss = None

        if targets is not None:
            loss = F.cross_entropy(
                logits.reshape(-1, vocab_size),
                targets.reshape(-1)
            )

        return logits, loss


# ============================================================
# BATCHES
# ============================================================

def get_batch(split):
    data = train_data if split == "train" else val_data

    ix = torch.randint(
        len(data) - BLOCK_SIZE - 1,
        (BATCH_SIZE,)
    )

    x = torch.stack([
        data[i:i + BLOCK_SIZE] for i in ix
    ])

    y = torch.stack([
        data[i + 1:i + BLOCK_SIZE + 1] for i in ix
    ])

    return x.to(DEVICE), y.to(DEVICE)


# ============================================================
# AVALIAÇÃO
# ============================================================

@torch.no_grad()
def estimate_loss(model):
    model.eval()

    results = {}

    for split in ["train", "val"]:
        losses = torch.zeros(EVAL_ITERS)

        for k in range(EVAL_ITERS):
            x, y = get_batch(split)
            _, loss = model(x, y)
            losses[k] = loss.item()

        results[split] = losses.mean().item()

    model.train()

    return results


# ============================================================
# CHECKPOINTS
# ============================================================

config = {
    "embedding": EMBEDDING,
    "heads": HEADS,
    "layers": LAYERS,
    "block": BLOCK_SIZE
}

train_config = {
    "batch_size": BATCH_SIZE,
    "max_steps": MAX_STEPS,
    "eval_interval": EVAL_INTERVAL,
    "eval_iters": EVAL_ITERS,
    "patience": PATIENCE,
    "learning_rate": LEARNING_RATE,
    "min_lr": MIN_LR,
    "weight_decay": WEIGHT_DECAY,
    "dropout": DROPOUT,
    "grad_clip": GRAD_CLIP
}


def checkpoint_data(model, optimizer, step, best_val, stale, history):
    return {
        "model": model.state_dict(),
        "optimizer": optimizer.state_dict(),
        "chars": chars,
        "vocab_size": vocab_size,
        "config": config,
        "train_config": train_config,
        "data_fingerprint": fingerprint,
        "completed_steps": step,
        "best_val_loss": best_val,
        "stale_evals": stale,
        "history": history,
        "version": "SN-A-IE-v5"
    }


def save_checkpoint(path, model, optimizer, step,
                    best_val, stale, history):
    torch.save(
        checkpoint_data(
            model, optimizer, step,
            best_val, stale, history
        ),
        path
    )


# ============================================================
# INICIALIZAÇÃO
# ============================================================

model = SolAI().to(DEVICE)

started_from_v4 = False

if WARM_START and OLD_CHECKPOINT.exists():
    print("\nCheckpoint v4 encontrado. Carregando pesos...")

    old = torch.load(
        OLD_CHECKPOINT,
        map_location=DEVICE,
        weights_only=False
    )

    if old.get("chars") != chars:
        raise ValueError(
            "O vocabulário mudou! Não é seguro reutilizar os pesos v4."
        )

    if old.get("vocab_size") != vocab_size:
        raise ValueError("O tamanho do vocabulário é diferente.")

    model.load_state_dict(old["model"], strict=True)

    started_from_v4 = True

    print("Pesos v4 carregados com sucesso!")
else:
    print("\nTreinamento começará com pesos novos.")

optimizer = torch.optim.AdamW(
    model.parameters(),
    lr=LEARNING_RATE,
    weight_decay=WEIGHT_DECAY
)

print(f"Parâmetros: {sum(p.numel() for p in model.parameters()):,}")
print(f"Inicialização: {'v4' if started_from_v4 else 'do zero'}")


# ============================================================
# HISTÓRICO
# ============================================================

history = []

if HISTORY_FILE.exists():
    HISTORY_FILE.unlink()


# ============================================================
# TREINAMENTO
# ============================================================

best_val_loss = float("inf")
stale_evals = 0

start_time = time.time()

print("\nIniciando treinamento...\n")

for step in range(1, MAX_STEPS + 1):

    # Learning rate com decaimento cosseno
    progress = step / MAX_STEPS

    lr = MIN_LR + 0.5 * (
        LEARNING_RATE - MIN_LR
    ) * (1 + math.cos(math.pi * progress))

    for param_group in optimizer.param_groups:
        param_group["lr"] = lr

    model.train()

    x, y = get_batch("train")

    _, loss = model(x, y)

    optimizer.zero_grad(set_to_none=True)
    loss.backward()

    torch.nn.utils.clip_grad_norm_(
        model.parameters(),
        GRAD_CLIP
    )

    optimizer.step()

    # Avaliação
    if step % EVAL_INTERVAL == 0 or step == 1:

        metrics = estimate_loss(model)

        train_loss = metrics["train"]
        val_loss = metrics["val"]
        gap = val_loss - train_loss

        improved = val_loss < best_val_loss

        if improved:
            best_val_loss = val_loss
            stale_evals = 0

            save_checkpoint(
                BEST_CHECKPOINT,
                model,
                optimizer,
                step,
                best_val_loss,
                stale_evals,
                history
            )

            status = "NOVO MELHOR MODELO!"
        else:
            stale_evals += 1
            status = f"Sem melhora {stale_evals}/{PATIENCE}"

        record = {
            "step": step,
            "train_loss": train_loss,
            "val_loss": val_loss,
            "gap": gap,
            "lr": lr,
            "best_val_loss": best_val_loss
        }

        history.append(record)

        with HISTORY_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

        elapsed = (time.time() - start_time) / 60

        print(
            f"Passo {step:5d} | "
            f"Treino: {train_loss:.4f} | "
            f"Validação: {val_loss:.4f} | "
            f"Gap: {gap:+.4f} | "
            f"LR: {lr:.7f}"
        )

        print(
            f"  {status} | "
            f"Melhor validação: {best_val_loss:.4f} | "
            f"Tempo: {elapsed:.1f} min"
        )

        save_checkpoint(
            LATEST_CHECKPOINT,
            model,
            optimizer,
            step,
            best_val_loss,
            stale_evals,
            history
        )

        if stale_evals >= PATIENCE:
            print("\nEARLY STOPPING!")
            print("A validação deixou de melhorar.")
            break


# ============================================================
# FINALIZAÇÃO
# ============================================================

if not BEST_CHECKPOINT.exists():
    raise RuntimeError("Nenhum checkpoint válido foi salvo.")

print("\n" + "=" * 60)
print("TREINAMENTO CONCLUÍDO")
print("=" * 60)

print(f"Melhor validação: {best_val_loss:.4f}")
print(f"Checkpoint: {BEST_CHECKPOINT}")
print(f"Histórico: {HISTORY_FILE}")
print(f"Tempo total: {(time.time() - start_time) / 60:.1f} minutos")

print("\nA Sol Nano A IE v5 está pronta!")
print("=" * 60)
