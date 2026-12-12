"""Find the chat ID for a private Telegram message you send to your bot."""

import re
from getpass import getpass

import requests


def main() -> int:
    marker = input("Enter the exact message you just sent your bot: ").strip()
    if not marker:
        print("Send your bot a unique message first.")
        return 1
    token = getpass("BotFather token (hidden): ").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        print("Expected a token from BotFather.")
        return 1
    try:
        with requests.Session() as session:
            session.trust_env = False
            response = session.post(
                f"https://api.telegram.org/bot{token}/getUpdates",
                json={"allowed_updates": ["message"]},
                timeout=10,
                allow_redirects=False,
            )
            if response.status_code != 200:
                print(
                    f"Telegram returned HTTP {response.status_code}. Check the token and bot setup."
                )
                return 1
            updates = response.json().get("result", [])
    except (requests.RequestException, ValueError):
        print("Could not read updates from Telegram.")
        return 1
    ids = set()
    for update in updates:
        message = update.get("message", {})
        chat = message.get("chat", {})
        if message.get("text") == marker and chat.get("type") == "private":
            ids.add(chat["id"])
    if len(ids) != 1:
        print("Send a fresh, unique message to the bot in a private chat and retry.")
        return 1
    print(f"TELEGRAM_CHAT_ID={ids.pop()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
