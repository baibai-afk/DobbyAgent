#!/usr/bin/env python3

"""Interactive .env configuration after setup."""



from __future__ import annotations



import argparse

import getpass

import os

import sys

from pathlib import Path

APP_NAME = "Orion Agent"





def _read_env(path: Path) -> list[str]:

    if not path.exists():

        return []

    return path.read_text(encoding="utf-8").splitlines()





def _write_env(path: Path, lines: list[str]) -> None:

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")





def _get_value(lines: list[str], key: str) -> str:

    prefix = f"{key}="

    for line in lines:

        if line.startswith(prefix):

            return line[len(prefix) :].strip()

    return ""





def _set_value(lines: list[str], key: str, value: str) -> list[str]:

    prefix = f"{key}="

    out: list[str] = []

    found = False

    for line in lines:

        if line.startswith(prefix):

            out.append(f"{prefix}{value}")

            found = True

        else:

            out.append(line)

    if not found:

        out.append(f"{prefix}{value}")

    return out





def _has_api_key(lines: list[str]) -> bool:

    for key in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):

        value = _get_value(lines, key)

        if value and not value.startswith("your-") and value not in {"sk-...", "sk-ant-..."}:

            return True

    return False





def run(*, non_interactive: bool = False) -> int:

    root = Path(__file__).resolve().parent.parent

    env_path = root / ".env"

    if not env_path.exists():

        example = root / ".env.example"

        if not example.exists():

            print("[configure_env] .env not found and no .env.example to copy.")

            return 1

        env_path.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")

        print(f"[configure_env] Created {env_path}")



    lines = _read_env(env_path)



    if _has_api_key(lines):

        print("[configure_env] API key already configured — skipping.")

        return 0



    if non_interactive:

        print("[configure_env] No API key configured — edit .env manually (non-interactive mode).")

        return 0



    print()

    print(f"Configure API key for {APP_NAME} (.env)")

    print("  1) DeepSeek  (recommended)")

    print("  2) OpenAI")

    print("  3) Anthropic")

    print("  s) Skip")

    choice = input("Choice [1]: ").strip().lower() or "1"



    if choice == "s":

        print("[configure_env] Skipped — edit .env manually.")

        return 0



    key_map = {"1": "DEEPSEEK_API_KEY", "2": "OPENAI_API_KEY", "3": "ANTHROPIC_API_KEY"}

    env_key = key_map.get(choice, "DEEPSEEK_API_KEY")

    api_key = getpass.getpass(f"{env_key}: ").strip()

    if not api_key:

        print("[configure_env] Empty key — skipped.")

        return 0



    lines = _set_value(lines, env_key, api_key)



    if env_key == "DEEPSEEK_API_KEY" and not _get_value(lines, "DEFAULT_MODEL"):

        lines = _set_value(lines, "DEFAULT_MODEL", "deepseek/deepseek-chat")



    workspace = str(root.resolve())

    if not _get_value(lines, "WORKSPACE_ROOT"):

        lines = _set_value(lines, "WORKSPACE_ROOT", workspace)



    _write_env(env_path, lines)

    print(f"[configure_env] Saved {env_key} to .env")

    try:
        sys.path.insert(0, str(root / "src"))
        from agent.config import reset_settings, get_settings

        reset_settings()
        get_settings()
        print("[configure_env] Synced API keys to coder CLI auth store.")
    except Exception as exc:
        print(f"[configure_env] Coder CLI auth sync skipped: {exc}")

    return 0





def main() -> int:

    parser = argparse.ArgumentParser(description=f"Configure {APP_NAME} .env")

    parser.add_argument(

        "-n",

        "--non-interactive",

        action="store_true",

        help="Skip prompts (for CI/automation)",

    )

    args = parser.parse_args()

    non_interactive = args.non_interactive or os.environ.get("CI", "").lower() in {"1", "true", "yes"}

    return run(non_interactive=non_interactive)





if __name__ == "__main__":

    sys.exit(main())

