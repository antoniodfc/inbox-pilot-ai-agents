#!/usr/bin/env python3
"""
Gestionnaire de profils — Agent Fleet
--------------------------------------
Permet de créer, lister, switcher et supprimer des profils de configuration.
Chaque profil est un fichier .env stocké dans le dossier profiles/.

Usage :
    python profiles.py              # Menu interactif
    python profiles.py list         # Lister les profils
    python profiles.py use <nom>    # Activer un profil
    python profiles.py create       # Créer un nouveau profil
    python profiles.py show         # Afficher le profil actif
    python profiles.py delete <nom> # Supprimer un profil
"""

import os
import sys
import shutil
import argparse
from pathlib import Path
from datetime import datetime

# ── Chemins ──────────────────────────────────────────────────────────────────

ROOT = Path(__file__).parent
PROFILES_DIR = ROOT / "profiles"
ENV_FILE = ROOT / ".env"
EXAMPLE_FILE = ROOT / ".env.example"

PROFILES_DIR.mkdir(exist_ok=True)

# ── Couleurs ANSI ─────────────────────────────────────────────────────────────

RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RED    = "\033[91m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
BLUE   = "\033[94m"
PURPLE = "\033[95m"
CYAN   = "\033[96m"

def c(color, text): return f"{color}{text}{RESET}"
def ok(msg):   print(f"  {c(GREEN,  '✓')} {msg}")
def err(msg):  print(f"  {c(RED,    '✗')} {msg}")
def info(msg): print(f"  {c(BLUE,   '→')} {msg}")
def warn(msg): print(f"  {c(YELLOW, '!')} {msg}")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _profile_path(name: str) -> Path:
    return PROFILES_DIR / f"{name}.env"


def _list_profiles() -> list[str]:
    return sorted(p.stem for p in PROFILES_DIR.glob("*.env"))


def _active_profile() -> str | None:
    """Retourne le nom du profil actif (via le fichier .active)."""
    active_file = PROFILES_DIR / ".active"
    if active_file.exists():
        name = active_file.read_text().strip()
        if _profile_path(name).exists():
            return name
    return None


def _set_active(name: str):
    (PROFILES_DIR / ".active").write_text(name)


def _read_env(path: Path) -> dict[str, str]:
    """Parse un fichier .env en dict (ignore commentaires et lignes vides)."""
    result = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, _, v = line.partition("=")
            result[k.strip()] = v.strip()
    return result


def _ask(prompt: str, default: str = "", secret: bool = False) -> str:
    """Demande une valeur à l'utilisateur avec une valeur par défaut."""
    display_default = "****" if (secret and default) else default
    suffix = f" {c(DIM, f'[{display_default}]')}" if default else ""
    try:
        value = input(f"  {c(CYAN, '?')} {prompt}{suffix} : ").strip()
        return value if value else default
    except (KeyboardInterrupt, EOFError):
        print()
        sys.exit(0)


def _confirm(prompt: str) -> bool:
    try:
        ans = input(f"  {c(YELLOW, '?')} {prompt} {c(DIM, '[o/N]')} : ").strip().lower()
        return ans in ("o", "oui", "y", "yes")
    except (KeyboardInterrupt, EOFError):
        print()
        return False


def _header():
    print()
    print(f"  {c(PURPLE, BOLD + '🤖 Agent Fleet — Gestionnaire de profils' + RESET)}")
    print(f"  {c(DIM, '─' * 45)}")
    print()


# ── Commandes ─────────────────────────────────────────────────────────────────

def cmd_list():
    """Affiche tous les profils disponibles."""
    _header()
    profiles = _list_profiles()
    active = _active_profile()

    if not profiles:
        warn("Aucun profil trouvé.")
        info(f"Crée ton premier profil avec : {c(CYAN, 'python profiles.py create')}")
        print()
        return

    print(f"  {c(BOLD, 'Profils disponibles :')}")
    print()
    for name in profiles:
        path = _profile_path(name)
        env = _read_env(path)
        gmail = env.get("GMAIL_ADDRESS", "—")
        profile_name = env.get("PROFILE_NAME", "—")
        modified = datetime.fromtimestamp(path.stat().st_mtime).strftime("%d/%m/%Y")

        if name == active:
            marker = c(GREEN, "● actif")
            label  = c(GREEN + BOLD, name)
        else:
            marker = c(DIM, "○")
            label  = c(BOLD, name)

        print(f"  {marker}  {label}")
        print(f"       {c(DIM, f'{profile_name} — {gmail} — modifié le {modified}')}")
        print()


def cmd_use(name: str):
    """Active un profil (copie vers .env)."""
    path = _profile_path(name)
    if not path.exists():
        err(f"Profil '{name}' introuvable.")
        print()
        sys.exit(1)

    shutil.copy2(path, ENV_FILE)
    _set_active(name)
    print()
    ok(f"Profil {c(GREEN + BOLD, name)} activé → .env mis à jour")
    info("Relance le container pour appliquer : "
         f"{c(CYAN, 'docker compose restart agent')}")
    print()


def cmd_show():
    """Affiche le contenu du profil actif."""
    _header()
    active = _active_profile()

    if not ENV_FILE.exists():
        err("Aucun fichier .env trouvé.")
        print()
        return

    if active:
        print(f"  {c(BOLD, 'Profil actif :')} {c(GREEN + BOLD, active)}")
    else:
        print(f"  {c(BOLD, 'Fichier .env actuel')} {c(DIM, '(profil inconnu)')}")
    print()

    env = _read_env(ENV_FILE)
    sections = {
        "DeepSeek":   ["DEEPSEEK_API_KEY", "LLM_MODEL"],
        "Gmail":      ["GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"],
        "Telegram":   ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"],
        "Profil":     ["PROFILE_NAME", "PROFILE_TITLE", "PROFILE_EMAIL",
                       "PROFILE_SKILLS", "PROFILE_LANGUAGES"],
        "Dashboard":  ["DASHBOARD_SECRET"],
        "Options":    ["POLL_INTERVAL", "FOLLOWUP_DAYS"],
    }
    SECRETS = {"DEEPSEEK_API_KEY", "GMAIL_APP_PASSWORD", "TELEGRAM_BOT_TOKEN",
               "TELEGRAM_CHAT_ID", "DASHBOARD_SECRET"}

    for section, keys in sections.items():
        print(f"  {c(BOLD + BLUE, section)}")
        for key in keys:
            val = env.get(key, "")
            if not val:
                display = c(DIM, "non défini")
            elif key in SECRETS and val:
                display = c(DIM, val[:4] + "****")
            else:
                display = val
            print(f"    {c(DIM, key.ljust(24))} {display}")
        print()


def cmd_create():
    """Assistant interactif pour créer un nouveau profil."""
    _header()
    print(f"  {c(BOLD, 'Création d\'un nouveau profil')}")
    print(f"  {c(DIM, 'Appuie sur Entrée pour garder la valeur entre [crochets]')}")
    print()

    # Nom du profil
    profiles = _list_profiles()
    while True:
        name = _ask("Nom du profil (ex: antonio, client-abc, perso)")
        if not name:
            err("Le nom ne peut pas être vide.")
            continue
        name = name.lower().replace(" ", "-")
        if name in profiles:
            warn(f"Le profil '{name}' existe déjà.")
            if not _confirm("Écraser ?"):
                continue
        break

    print()
    print(f"  {c(BOLD + BLUE, '── DeepSeek API ──')}")
    deepseek_key = _ask("DEEPSEEK_API_KEY", secret=True)
    llm_model    = _ask("LLM_MODEL", default="deepseek-chat")

    print()
    print(f"  {c(BOLD + BLUE, '── Gmail ──')}")
    gmail_addr = _ask("GMAIL_ADDRESS (ex: prenom.nom@gmail.com)")
    gmail_pass = _ask("GMAIL_APP_PASSWORD (16 chars)", secret=True)

    print()
    print(f"  {c(BOLD + BLUE, '── Telegram ──')}")
    tg_token   = _ask("TELEGRAM_BOT_TOKEN", secret=True)
    tg_chat_id = _ask("TELEGRAM_CHAT_ID")

    print()
    print(f"  {c(BOLD + BLUE, '── Profil utilisateur ──')}")
    p_name  = _ask("PROFILE_NAME (ton nom complet)")
    p_title = _ask("PROFILE_TITLE", default="DevOps Engineer - Freelance")
    p_email = _ask("PROFILE_EMAIL", default=gmail_addr)
    p_skills = _ask("PROFILE_SKILLS (virgule-séparées)",
                    default="Kubernetes, Docker, Terraform, AWS, Python")
    p_exp   = _ask("PROFILE_EXPERIENCE (résumé court)")
    p_langs = _ask("PROFILE_LANGUAGES", default="Français, Anglais")

    print()
    print(f"  {c(BOLD + BLUE, '── Dashboard & Options ──')}")
    dashboard_secret = _ask("DASHBOARD_SECRET", default="", secret=True)
    poll_interval    = _ask("POLL_INTERVAL (secondes)", default="30")
    followup_days    = _ask("FOLLOWUP_DAYS", default="7")

    # Génère le fichier
    content = f"""# Profil : {name}
# Créé le {datetime.now().strftime('%Y-%m-%d %H:%M')}

# === DEEPSEEK ===
DEEPSEEK_API_KEY={deepseek_key}
DEEPSEEK_BASE_URL=https://api.deepseek.com
LLM_MODEL={llm_model}

# === GMAIL ===
GMAIL_ADDRESS={gmail_addr}
GMAIL_APP_PASSWORD={gmail_pass}
GMAIL_IMAP_SERVER=imap.gmail.com
GMAIL_SMTP_SERVER=smtp.gmail.com

# === TELEGRAM ===
TELEGRAM_BOT_TOKEN={tg_token}
TELEGRAM_CHAT_ID={tg_chat_id}

# === PROFIL ===
PROFILE_NAME={p_name}
PROFILE_TITLE={p_title}
PROFILE_EMAIL={p_email}
PROFILE_SKILLS={p_skills}
PROFILE_EXPERIENCE={p_exp}
PROFILE_LANGUAGES={p_langs}

# === GOOGLE CALENDAR (optionnel) ===
GOOGLE_CREDENTIALS_PATH=./credentials.json
GOOGLE_CALENDAR_ID=primary

# === DASHBOARD WEB ===
DASHBOARD_SECRET={dashboard_secret}

# === REDIS ===
REDIS_URL=redis://redis:6379/0

# === PARAMÈTRES AGENT ===
POLL_INTERVAL={poll_interval}
FOLLOWUP_DAYS={followup_days}
"""
    path = _profile_path(name)
    path.write_text(content)

    print()
    ok(f"Profil {c(GREEN + BOLD, name)} sauvegardé → {c(DIM, str(path))}")

    if _confirm(f"Activer le profil '{name}' maintenant ?"):
        cmd_use(name)
    else:
        info(f"Pour l'activer plus tard : {c(CYAN, f'python profiles.py use {name}')}")
        print()


def cmd_delete(name: str):
    """Supprime un profil."""
    path = _profile_path(name)
    if not path.exists():
        err(f"Profil '{name}' introuvable.")
        print()
        sys.exit(1)

    print()
    if not _confirm(f"Supprimer définitivement le profil '{c(RED, name)}' ?"):
        info("Annulé.")
        print()
        return

    active = _active_profile()
    path.unlink()

    if active == name:
        (PROFILES_DIR / ".active").unlink(missing_ok=True)
        warn("C'était le profil actif. "
             f"Active-en un autre avec : {c(CYAN, 'python profiles.py use <nom>')}")
    else:
        ok(f"Profil '{name}' supprimé.")
    print()


# ── Menu interactif ───────────────────────────────────────────────────────────

def interactive_menu():
    """Menu interactif quand aucune commande n'est passée."""
    _header()

    profiles = _list_profiles()
    active = _active_profile()

    # Affiche le profil actif
    if active:
        info(f"Profil actif : {c(GREEN + BOLD, active)}")
    else:
        warn("Aucun profil actif.")
    print()

    # Menu
    options = []
    if profiles:
        options.append(("Changer de profil", "switch"))
    options.append(("Créer un nouveau profil", "create"))
    if profiles:
        options.append(("Afficher le profil actif", "show"))
        options.append(("Supprimer un profil", "delete"))
    options.append(("Quitter", "quit"))

    print(f"  {c(BOLD, 'Que veux-tu faire ?')}")
    print()
    for i, (label, _) in enumerate(options, 1):
        print(f"  {c(CYAN, str(i) + '.')} {label}")
    print()

    try:
        choice = input(f"  {c(CYAN, '?')} Choix : ").strip()
    except (KeyboardInterrupt, EOFError):
        print()
        sys.exit(0)

    try:
        idx = int(choice) - 1
        if idx < 0 or idx >= len(options):
            raise ValueError
    except ValueError:
        err("Choix invalide.")
        print()
        sys.exit(1)

    action = options[idx][1]

    if action == "quit":
        sys.exit(0)

    elif action == "create":
        cmd_create()

    elif action == "show":
        cmd_show()

    elif action == "switch":
        print()
        print(f"  {c(BOLD, 'Profils disponibles :')}")
        print()
        for i, name in enumerate(profiles, 1):
            env = _read_env(_profile_path(name))
            gmail = env.get("GMAIL_ADDRESS", "—")
            marker = c(GREEN, "● ") if name == active else "  "
            print(f"  {c(CYAN, str(i) + '.')} {marker}{c(BOLD, name)} {c(DIM, f'— {gmail}')}")
        print()
        try:
            pick = input(f"  {c(CYAN, '?')} Numéro du profil : ").strip()
            idx = int(pick) - 1
            if 0 <= idx < len(profiles):
                cmd_use(profiles[idx])
            else:
                err("Numéro invalide.")
                print()
        except (ValueError, KeyboardInterrupt, EOFError):
            print()

    elif action == "delete":
        print()
        print(f"  {c(BOLD, 'Quel profil supprimer ?')}")
        print()
        for i, name in enumerate(profiles, 1):
            print(f"  {c(CYAN, str(i) + '.')} {name}")
        print()
        try:
            pick = input(f"  {c(CYAN, '?')} Numéro : ").strip()
            idx = int(pick) - 1
            if 0 <= idx < len(profiles):
                cmd_delete(profiles[idx])
            else:
                err("Numéro invalide.")
                print()
        except (ValueError, KeyboardInterrupt, EOFError):
            print()


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Gestionnaire de profils Agent Fleet",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemples :
  python profiles.py                 # Menu interactif
  python profiles.py list            # Lister les profils
  python profiles.py create          # Créer un profil
  python profiles.py use antonio     # Activer le profil 'antonio'
  python profiles.py show            # Afficher le profil actif
  python profiles.py delete antonio  # Supprimer le profil 'antonio'
""")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("list",   help="Lister les profils disponibles")
    sub.add_parser("create", help="Créer un nouveau profil")
    sub.add_parser("show",   help="Afficher le profil actif")

    p_use = sub.add_parser("use", help="Activer un profil")
    p_use.add_argument("name", help="Nom du profil")

    p_del = sub.add_parser("delete", help="Supprimer un profil")
    p_del.add_argument("name", help="Nom du profil")

    args = parser.parse_args()

    if args.cmd is None:
        interactive_menu()
    elif args.cmd == "list":
        cmd_list()
    elif args.cmd == "create":
        cmd_create()
    elif args.cmd == "show":
        cmd_show()
    elif args.cmd == "use":
        cmd_use(args.name)
    elif args.cmd == "delete":
        cmd_delete(args.name)


if __name__ == "__main__":
    main()
