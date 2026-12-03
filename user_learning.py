from pathlib import Path
import sqlite3
import re
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher

# ============================================================
# SOL AI — USER LEARNING SYSTEM 1.0
# Aprendizado explícito por perguntas e respostas ensinadas
# ============================================================

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "data" / "knowledge" / "user_learning.db"


def normalize(text: str) -> str:
    """Normaliza texto para comparar perguntas sem diferenciar caixa/acento."""
    text = text.strip().lower()
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


class UserLearning:
    def __init__(self, db_path=DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self):
        with self._connect() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS taught_answers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question TEXT NOT NULL,
                    normalized_question TEXT NOT NULL UNIQUE,
                    answer TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            con.commit()

    def teach(self, question: str, answer: str):
        question = question.strip()
        answer = answer.strip()

        if len(question) < 3:
            return False, "A pergunta precisa ter pelo menos 3 caracteres."

        if len(answer) < 1:
            return False, "A resposta não pode ficar vazia."

        if len(question) > 500 or len(answer) > 3000:
            return False, "Limite: 500 caracteres na pergunta e 3000 na resposta."

        normalized = normalize(question)
        if not normalized:
            return False, "Não consegui reconhecer a pergunta."

        with self._connect() as con:
            existing = con.execute(
                "SELECT id FROM taught_answers WHERE normalized_question = ?",
                (normalized,)
            ).fetchone()

            if existing:
                return False, (
                    f"Essa pergunta já foi ensinada (ID {existing['id']}). "
                    "Use /esquecer ID antes de ensinar uma resposta diferente."
                )

            con.execute("""
                INSERT INTO taught_answers
                    (question, normalized_question, answer, created_at)
                VALUES (?, ?, ?, ?)
            """, (
                question,
                normalized,
                answer,
                datetime.now().isoformat(timespec="seconds")
            ))
            con.commit()

        return True, "Aprendi essa resposta! Ela ficará salva neste computador."

    def answer(self, question: str):
        from difflib import SequenceMatcher

        normalized = normalize(question)

        if not normalized:
            return None

        with self._connect() as con:
            rows = con.execute(
                "SELECT id, question, normalized_question, answer FROM taught_answers"
            ).fetchall()

        matches = []

        for row in rows:
            similarity = SequenceMatcher(
                None,
                normalized,
                row["normalized_question"]
            ).ratio()

            if similarity >= 0.88:
                matches.append((similarity, row))

        if not matches:
            return None

        matches.sort(key=lambda item: item[0], reverse=True)

        if len(matches) > 1:
            if matches[0][0] - matches[1][0] < 0.05:
                return None

        row = matches[0][1]

        return {
            "id": row["id"],
            "question": row["question"],
            "answer": row["answer"]
        }

    def list_all(self):
        with self._connect() as con:
            return con.execute("""
                SELECT id, question, answer, created_at
                FROM taught_answers
                ORDER BY id DESC
            """).fetchall()

    def forget(self, memory_id: int):
        with self._connect() as con:
            cursor = con.execute(
                "DELETE FROM taught_answers WHERE id = ?",
                (memory_id,)
            )
            con.commit()
            return cursor.rowcount > 0


def print_help():
    print("""
Comandos de aprendizado:
  /ensinar pergunta => resposta
      Ensina uma resposta à Sol.

  /ensinar pesquisar: assunto
      Pesquisa na Wikipédia e salva documentos no Supabase.

  /ensinar status | fontes | pausar | continuar | ajuda
      Controla e acompanha as pesquisas na nuvem.

  /memorias
      Mostra tudo que foi ensinado.

  /esquecer ID
      Apaga uma memória pelo ID.

  /limpar
      Limpa o histórico temporário da conversa.

  sair
      Fecha o chat.

Exemplo:
  /ensinar Qual é a cor favorita do Yan? => Amarelo.
""")


def handle_learning_command(text: str, learner: UserLearning):
    """Retorna (comando_reconhecido, mensagem)."""
    stripped = text.strip()

    if stripped.lower() in ("/ajuda", "/help"):
        print_help()
        return True, None

    if stripped.lower().startswith("/ensinar"):
        content = stripped[len("/ensinar"):].strip()

        if "=>" not in content:
            return True, "Formato: /ensinar pergunta => resposta"

        question, answer = content.split("=>", 1)
        ok, message = learner.teach(question, answer)
        return True, message

    if stripped.lower() == "/memorias":
        memories = learner.list_all()

        if not memories:
            return True, "Ainda não ensinaram nada para mim."

        print("\n========== MEMÓRIAS DA SOL ==========")
        for item in memories:
            answer = item["answer"].replace("\n", " ")
            if len(answer) > 180:
                answer = answer[:177] + "..."
            print(f"\nID {item['id']} | {item['question']}")
            print(f"Resposta: {answer}")
        print("\n=====================================")
        return True, f"Tenho {len(memories)} memória(s) salva(s)."

    if stripped.lower().startswith("/esquecer"):
        parts = stripped.split(maxsplit=1)

        if len(parts) != 2 or not parts[1].isdigit():
            return True, "Formato: /esquecer ID"

        deleted = learner.forget(int(parts[1]))
        if deleted:
            return True, "Memória apagada."
        return True, "Não encontrei uma memória com esse ID."

    return False, None
