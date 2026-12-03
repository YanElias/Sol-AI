
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent

COMMANDS = {
    "1": {
        "name": "Preparar conhecimento (SKE)",
        "file": "prepare_corpus.py"
    },
    "2": {
        "name": "Pesquisar e coletar na internet",
        "file": "sol_internet.py"
    },
    "3": {
        "name": "Treinar a Sol Nano A",
        "file": "train.py"
    },
    "4": {
        "name": "Conversar com a Sol",
        "file": "chat.py"
    }
}


def run_file(filename, extra_args=None):
    path = BASE / filename

    if not path.exists():
        print(f"\nArquivo não encontrado: {filename}")
        return

    print(f"\nExecutando {filename}...\n")

    command = [sys.executable, str(path)]

    if extra_args:
        command.extend(extra_args)

    try:
        subprocess.run(command, cwd=BASE, check=False)
    except KeyboardInterrupt:
        print("\nOperação interrompida.")
    except Exception as error:
        print(f"\nErro: {error}")


def show_header():
    print("\033[93m")
    print("  ☀️  SOL AI")
    print("  Sol Artificial Intelligence")
    print("  Main Control Center 1.0")
    print("\033[0m")
    print("=" * 42)


def main():
    while True:
        show_header()

        for key, item in COMMANDS.items():
            print(f" [{key}] {item['name']}")

        print(" [5] Estatísticas do conhecimento")
        print(" [6] Coleta personalizada")
        print(" [0] Sair")

        print("=" * 42)

        choice = input("Sol AI > ").strip()

        if choice in COMMANDS:
            run_file(COMMANDS[choice]["file"])

        elif choice == "5":
            run_file("prepare_corpus.py", ["--stats"])

        elif choice == "6":
            topic = input("\nQual assunto pesquisar? ").strip()

            if topic:
                run_file(
                    "sol_internet.py",
                    ["--query", topic, "--pages", "5"]
                )
            else:
                print("Nenhum assunto informado.")

        elif choice == "0":
            print("\nAté logo! ☀️")
            break

        else:
            print("\nOpção inválida.")

        input("\nPressione ENTER para voltar ao menu...")
        print("\n" * 2)


if __name__ == "__main__":
    main()
