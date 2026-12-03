
from pathlib import Path
from datetime import datetime, timezone
import argparse
import hashlib
import json
import random
import re
import sqlite3

# ============================================================
# SOL KNOWLEDGE ENGINE — SKE 2.0
# Document-level split / Anti-data-leakage
# ============================================================

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
RAW = DATA / "raw"
KNOWLEDGE = DATA / "knowledge"

DATABASE = KNOWLEDGE / "knowledge.db"
DOCUMENTS_JSONL = KNOWLEDGE / "documents.jsonl"
TRAINING_JSONL = KNOWLEDGE / "training.jsonl"

CORPUS = DATA / "corpus.txt"
TRAIN = DATA / "train.txt"
VALIDATION = DATA / "validation.txt"

SEED = 42
VALIDATION_RATIO = 0.20
MIN_PARAGRAPH_LENGTH = 40

LEGACY_PATH = str(CORPUS.resolve())


# ============================================================
# UTILITÁRIOS
# ============================================================

def now():
    return datetime.now(timezone.utc).isoformat()


def file_hash(path):
    digest = hashlib.sha256()

    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def text_hash(text):
    normalized = re.sub(r"\s+", " ", text).strip().lower()
    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()


def clean_text(text):
    text = text.replace("\ufeff", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_paragraphs(text):
    text = clean_text(text)

    return [
        paragraph.strip()
        for paragraph in re.split(r"\n\s*\n", text)
        if len(paragraph.strip()) >= MIN_PARAGRAPH_LENGTH
    ]


def prepare_folders():
    DATA.mkdir(parents=True, exist_ok=True)
    RAW.mkdir(parents=True, exist_ok=True)
    KNOWLEDGE.mkdir(parents=True, exist_ok=True)


# ============================================================
# BANCO DE CONHECIMENTO
# ============================================================

def connect():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")

    connection.executescript("""
        CREATE TABLE IF NOT EXISTS sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT NOT NULL UNIQUE,
            file_hash TEXT NOT NULL,
            imported_at TEXT NOT NULL,
            paragraph_count INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            content_hash TEXT NOT NULL UNIQUE,
            character_count INTEGER NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS source_documents (
            source_id INTEGER NOT NULL,
            document_id INTEGER NOT NULL,
            PRIMARY KEY (source_id, document_id),
            FOREIGN KEY(source_id) REFERENCES sources(id)
                ON DELETE CASCADE,
            FOREIGN KEY(document_id) REFERENCES documents(id)
                ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_documents_hash
        ON documents(content_hash);

        CREATE INDEX IF NOT EXISTS idx_source_documents_document
        ON source_documents(document_id);
    """)

    connection.commit()
    return connection


# ============================================================
# IMPORTAÇÃO DE FONTES
# ============================================================

def get_source_files(connection):
    files = []

    # Importa o corpus antigo uma única vez ou quando ele mudar.
    if CORPUS.exists():
        legacy = connection.execute(
            "SELECT id FROM sources WHERE path = ?",
            (LEGACY_PATH,)
        ).fetchone()

        if legacy is None:
            files.append(CORPUS)

    # Importa todos os TXT encontrados em data/raw.
    if RAW.exists():
        files.extend(RAW.rglob("*.txt"))

    return sorted(set(files), key=lambda path: str(path))


def import_source(connection, path):
    absolute_path = str(path.resolve())

    try:
        current_hash = file_hash(path)
    except Exception as error:
        print(f"Erro verificando {path.name}: {error}")
        return 0, False

    source = connection.execute(
        "SELECT * FROM sources WHERE path = ?",
        (absolute_path,)
    ).fetchone()

    if source and source["file_hash"] == current_hash:
        return 0, False

    try:
        content = path.read_text(
            encoding="utf-8",
            errors="replace"
        )
    except Exception as error:
        print(f"Erro lendo {path.name}: {error}")
        return 0, False

    paragraphs = split_paragraphs(content)

    if source:
        source_id = source["id"]

        connection.execute(
            "DELETE FROM source_documents WHERE source_id = ?",
            (source_id,)
        )

        connection.execute(
            """
            UPDATE sources
            SET file_hash = ?, imported_at = ?, paragraph_count = 0
            WHERE id = ?
            """,
            (current_hash, now(), source_id)
        )
    else:
        cursor = connection.execute(
            """
            INSERT INTO sources
            (path, file_hash, imported_at, paragraph_count)
            VALUES (?, ?, ?, 0)
            """,
            (absolute_path, current_hash, now())
        )

        source_id = cursor.lastrowid

    imported = 0

    for paragraph in paragraphs:
        fingerprint = text_hash(paragraph)

        connection.execute(
            """
            INSERT OR IGNORE INTO documents
            (content, content_hash, character_count, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (paragraph, fingerprint, len(paragraph), now())
        )

        document = connection.execute(
            "SELECT id FROM documents WHERE content_hash = ?",
            (fingerprint,)
        ).fetchone()

        connection.execute(
            """
            INSERT OR IGNORE INTO source_documents
            (source_id, document_id)
            VALUES (?, ?)
            """,
            (source_id, document["id"])
        )

        imported += 1

    connection.execute(
        "UPDATE sources SET paragraph_count = ? WHERE id = ?",
        (imported, source_id)
    )

    # Remove documentos sem nenhuma fonte.
    connection.execute("""
        DELETE FROM documents
        WHERE id NOT IN (
            SELECT document_id FROM source_documents
        )
    """)

    connection.commit()

    print(f"Importado: {path.name} ({imported} parágrafos)")
    return imported, True


def import_all(connection):
    files = get_source_files(connection)

    total = 0
    changed = 0

    print("\n📚 Importando fontes...")

    for path in files:
        amount, was_changed = import_source(connection, path)

        total += amount

        if was_changed:
            changed += 1

    print(f"\nFontes verificadas: {len(files)}")
    print(f"Fontes atualizadas: {changed}")
    print(f"Parágrafos processados: {total}")


# ============================================================
# EXPORTAÇÃO DOS DOCUMENTOS
# ============================================================

def get_documents(connection):
    return connection.execute("""
        SELECT
            d.id,
            d.content,
            d.content_hash,
            d.character_count,
            GROUP_CONCAT(s.path, ' | ') AS sources
        FROM documents d
        LEFT JOIN source_documents sd
            ON sd.document_id = d.id
        LEFT JOIN sources s
            ON s.id = sd.source_id
        GROUP BY d.id
        ORDER BY d.id
    """).fetchall()


def export_jsonl(connection):
    documents = get_documents(connection)

    with DOCUMENTS_JSONL.open("w", encoding="utf-8") as file:
        for document in documents:
            item = {
                "id": document["id"],
                "text": document["content"],
                "hash": document["content_hash"],
                "characters": document["character_count"],
                "sources": document["sources"] or ""
            }

            file.write(
                json.dumps(item, ensure_ascii=False) + "\n"
            )

    return documents


# ============================================================
# AGRUPAMENTO DE FONTES
# ============================================================

def build_source_groups(connection):
    """
    Agrupa fontes que compartilham parágrafos.

    Isso evita que um mesmo documento apareça em grupos
    diferentes de treinamento e validação.
    """

    rows = connection.execute("""
        SELECT
            d.id AS document_id,
            d.content,
            d.content_hash,
            d.character_count,
            s.id AS source_id,
            s.path AS source_path
        FROM documents d
        LEFT JOIN source_documents sd
            ON sd.document_id = d.id
        LEFT JOIN sources s
            ON s.id = sd.source_id
        ORDER BY d.id, s.id
    """).fetchall()

    parent = {}
    source_paths = {}
    document_sources = {}
    document_data = {}

    def find(item):
        parent.setdefault(item, item)

        if parent[item] != item:
            parent[item] = find(parent[item])

        return parent[item]

    def union(a, b):
        root_a = find(a)
        root_b = find(b)

        if root_a != root_b:
            parent[root_b] = root_a

    for row in rows:
        document_id = row["document_id"]

        document_data[document_id] = {
            "id": document_id,
            "content": row["content"],
            "hash": row["content_hash"],
            "characters": row["character_count"]
        }

        source_id = row["source_id"]
        source_path = row["source_path"]

        if source_id is None:
            continue

        # O corpus antigo é agregado, não é uma fonte individual.
        if source_path == LEGACY_PATH:
            continue

        source_paths[source_id] = source_path
        document_sources.setdefault(document_id, set())
        document_sources[document_id].add(source_id)

        find(source_id)

    # Fontes que compartilham documentos ficam no mesmo grupo.
    for source_ids in document_sources.values():
        source_ids = list(source_ids)

        if len(source_ids) > 1:
            first = source_ids[0]

            for other in source_ids[1:]:
                union(first, other)

    groups = {}

    for document_id, source_ids in document_sources.items():
        if not source_ids:
            continue

        root = find(next(iter(source_ids)))

        groups.setdefault(root, {
            "documents": [],
            "sources": set()
        })

        groups[root]["documents"].append(
            document_data[document_id]
        )

        groups[root]["sources"].update(source_ids)

    # Conteúdo que só existe no corpus antigo não entra na validação.
    legacy_documents = []

    for document_id, document in document_data.items():
        if document_id not in document_sources:
            legacy_documents.append(document)

    for group in groups.values():
        group["source_names"] = sorted(
            source_paths[source_id]
            for source_id in group["sources"]
        )

    return list(groups.values()), legacy_documents


# ============================================================
# PREPARAÇÃO DO TREINAMENTO
# ============================================================

def prepare_training(connection):
    groups, legacy_documents = build_source_groups(connection)

    if len(groups) < 2:
        print("\nERRO: precisamos de pelo menos 2 grupos de fontes.")
        print("Adicione mais arquivos TXT em data/raw.")
        print("A validação não será criada com uma divisão insegura.")
        return False

    rng = random.Random(SEED)
    rng.shuffle(groups)

    validation_count = max(
        1,
        round(len(groups) * VALIDATION_RATIO)
    )

    validation_groups = groups[:validation_count]
    training_groups = groups[validation_count:]

    training = []
    validation = []

    training_sources = []
    validation_sources = []

    for group in training_groups:
        training.extend(group["documents"])
        training_sources.extend(group["source_names"])

    for group in validation_groups:
        validation.extend(group["documents"])
        validation_sources.extend(group["source_names"])

    # O conteúdo sem origem individual fica somente no treino.
    training.extend(legacy_documents)

    rng.shuffle(training)
    rng.shuffle(validation)

    train_text = "\n\n".join(
        item["content"] for item in training
    )

    validation_text = "\n\n".join(
        item["content"] for item in validation
    )

    # O corpus completo é apenas um arquivo de consulta/arquivo.
    all_documents = training + validation

    corpus_text = "\n\n".join(
        item["content"] for item in all_documents
    )

    CORPUS.write_text(corpus_text, encoding="utf-8")
    TRAIN.write_text(train_text, encoding="utf-8")
    VALIDATION.write_text(validation_text, encoding="utf-8")

    with TRAINING_JSONL.open("w", encoding="utf-8") as file:
        for item in training:
            entry = {
                "id": item["id"],
                "text": item["content"],
                "hash": item["hash"],
                "split": "train"
            }

            file.write(
                json.dumps(entry, ensure_ascii=False) + "\n"
            )

        for item in validation:
            entry = {
                "id": item["id"],
                "text": item["content"],
                "hash": item["hash"],
                "split": "validation"
            }

            file.write(
                json.dumps(entry, ensure_ascii=False) + "\n"
            )

    print("\n🧠 SKE 2.0 — DIVISÃO SEGURA")
    print("=" * 48)
    print(f"Grupos de fontes: {len(groups)}")
    print(f"Grupos de treinamento: {len(training_groups)}")
    print(f"Grupos de validação: {len(validation_groups)}")
    print(f"Documentos no treinamento: {len(training)}")
    print(f"Documentos na validação: {len(validation)}")
    print(f"Documentos legados no treino: {len(legacy_documents)}")
    print(f"Caracteres de treino: {len(train_text):,}")
    print(f"Caracteres de validação: {len(validation_text):,}")
    print("=" * 48)

    if validation:
        print("\nValidação:")
        print("  " + "\n  ".join(
            Path(path).name
            for path in sorted(set(validation_sources))
        ))

    print("\nArquivos gerados:")
    print(f"  {CORPUS}")
    print(f"  {TRAIN}")
    print(f"  {VALIDATION}")
    print(f"  {TRAINING_JSONL}")

    return True


# ============================================================
# ESTATÍSTICAS
# ============================================================

def show_stats(connection):
    sources = connection.execute(
        "SELECT COUNT(*) FROM sources"
    ).fetchone()[0]

    documents = connection.execute(
        "SELECT COUNT(*) FROM documents"
    ).fetchone()[0]

    characters = connection.execute(
        "SELECT COALESCE(SUM(character_count), 0) FROM documents"
    ).fetchone()[0]

    print("\n☀️ SOL KNOWLEDGE ENGINE — SKE 2.0")
    print("=" * 48)
    print(f"Fontes cadastradas: {sources}")
    print(f"Documentos únicos: {documents}")
    print(f"Total de caracteres: {characters:,}")
    print(f"Banco: {DATABASE}")
    print(f"Documentos: {DOCUMENTS_JSONL}")
    print(f"Treinamento: {TRAINING_JSONL}")
    print("=" * 48)


# ============================================================
# EXECUÇÃO
# ============================================================

def main():
    parser = argparse.ArgumentParser(
        description="Sol Knowledge Engine — SKE 2.0"
    )

    parser.add_argument(
        "--stats",
        action="store_true",
        help="Mostra estatísticas do conhecimento"
    )

    args = parser.parse_args()

    prepare_folders()

    print("☀️ SOL AI — SOL KNOWLEDGE ENGINE 2.0")
    print("=" * 48)

    connection = connect()

    try:
        if args.stats:
            show_stats(connection)
            return

        import_all(connection)

        documents = export_jsonl(connection)

        if prepare_training(connection):
            print("\nSKE 2.0 finalizada com sucesso!")

        show_stats(connection)

    finally:
        connection.close()


if __name__ == "__main__":
    main()
