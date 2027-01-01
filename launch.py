"""One-command setup and launch; nothing is installed without consent."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys

APP_NAME = "StageVigie"
APP_MODULE = "src.stagevigie"
DEPENDENCY_FILE = "requirements.txt"
INSTALL_ARGS = ('-r', 'requirements.txt')
STAMP = ".stagevigie-setup-sha256"


def main(argv=None, *, root=None):
    parser = argparse.ArgumentParser(description=f"Prépare et lance {APP_NAME} en local.")
    parser.add_argument("--setup-only", action="store_true", help="Préparer seulement les dépendances.")
    parser.add_argument("--repair", action="store_true", help="Revérifier/réinstaller les dépendances après accord.")
    parser.add_argument("--no-browser", action="store_true", help="Afficher l’adresse locale sans ouvrir le navigateur.")
    args = parser.parse_args(argv)
    if sys.version_info < (3, 10):
        print("Python 3.10 minimum est requis : https://www.python.org/downloads/", file=sys.stderr)
        return 1
    root = Path(root) if root is not None else Path(__file__).resolve().parent
    env = root / ".venv"
    if env.is_symlink():
        print("Le dossier .venv est un lien symbolique ; utilise un environnement local ordinaire.", file=sys.stderr)
        return 1
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    stamp = env / STAMP
    try:
        wanted = hashlib.sha256((root / DEPENDENCY_FILE).read_bytes()).hexdigest()
        ready = False
        if not args.repair and python.is_file() and stamp.is_file():
            try:
                ready = stamp.read_text(encoding="ascii").strip() == wanted
            except (OSError, UnicodeError):
                pass  # An interrupted or damaged marker is not a ready setup.
        if not ready:
            print(f"{APP_NAME} doit préparer ses dépendances Python gratuites dans .venv. Une connexion Internet peut être nécessaire.")
            try:
                consent = input("Continuer l’installation locale ? [o/N] ").strip().casefold()
            except EOFError:
                consent = ""
            if consent not in {"o", "oui", "y", "yes"}:
                print("Annulé : aucune installation ni ouverture.")
                return 0
            stamp.unlink(missing_ok=True)
            if not python.is_file():
                subprocess.run([sys.executable, "-m", "venv", str(env)], cwd=root, check=True)
            options = ["--force-reinstall"] if args.repair else []
            subprocess.run([str(python), "-m", "pip", "install", *options, *INSTALL_ARGS], cwd=root, check=True)
            stamp.write_text(wanted+"\n", encoding="ascii")
        if args.setup_only:
            print(f"{APP_NAME} est prêt.")
            return 0
        command = [str(python), "-m", APP_MODULE]
        if args.no_browser:
            command.append("--no-browser")
        result = subprocess.run(command, cwd=root)
        if result.returncode:
            print("En cas de dépendance manquante, relance avec --repair.", file=sys.stderr)
        return result.returncode
    except (OSError, UnicodeError, subprocess.CalledProcessError) as error:
        print(f"Échec de préparation ou de lancement ({type(error).__name__}). Vérifie Python et réessaie avec --repair.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
