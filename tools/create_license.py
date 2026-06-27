"""Developer tool to create license records."""

import argparse
import hashlib
import secrets
import string
from datetime import UTC, datetime, timedelta


def generate_key() -> str:
    """Generate a random license key."""
    alphabet = string.ascii_uppercase + string.digits

    parts = []
    for _ in range(4):
        part = "".join(secrets.choice(alphabet) for _ in range(4))
        parts.append(part)

    return "MOOCS-" + "-".join(parts)


def hash_key(key: str) -> str:
    """Return SHA-256 license key hash."""
    return "sha256:" + hashlib.sha256(key.encode("utf-8")).hexdigest()


def build_expires_at(days: int | None) -> str | None:
    """Build expires_at value."""
    if days is None:
        return None

    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a Moocs CLI license.")
    group = parser.add_mutually_exclusive_group(required=True)

    group.add_argument("--days", type=int, help="License duration in days.")
    group.add_argument("--lifetime", action="store_true", help="Create lifetime license.")

    parser.add_argument("--plan", default="trial", help="License plan name.")

    args = parser.parse_args()

    key = generate_key()
    expires_at = None if args.lifetime else build_expires_at(args.days)
    plan = "lifetime" if args.lifetime else args.plan

    print()
    print("LICENSE KEY")
    print(key)
    print()
    print("LICENSE JSON RECORD")
    print("{")
    print(f'  "key_hash": "{hash_key(key)}",')
    print(f'  "plan": "{plan}",')
    if expires_at is None:
        print('  "expires_at": null,')
    else:
        print(f'  "expires_at": "{expires_at}",')
    print('  "revoked": false')
    print("}")


if __name__ == "__main__":
    main()