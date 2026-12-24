"""Create the local env file once without printing secrets or replacing user settings."""

from pathlib import Path
from secrets import token_urlsafe

GENERATED = {
    "QUOTE_SIGNING_KEY",
    "FIELD_ENCRYPTION_KEY",
    "DEMO_USER_PASSWORD",
    "DEMO_OPERATOR_PASSWORD",
    "DEMO_ADMIN_PASSWORD",
}


def main() -> None:
    sample = Path(".env.example").read_text(encoding="utf-8")
    try:
        with Path(".env").open("x", encoding="utf-8") as output:
            for line in sample.splitlines():
                if line.removesuffix("=") in GENERATED and line.endswith("="):
                    line += token_urlsafe(32)
                print(line, file=output)
    except FileExistsError:
        print("Keeping existing .env. Compare with .env.example for new variables.")
    else:
        print("Created .env. See RUNBOOK.md for provider keys.")


if __name__ == "__main__":
    main()
