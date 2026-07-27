"""License management."""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from moocs_cli import store

DEV_KEY = "MOOCS-DEV-KEY"
TRIAL_KEY = "MOOCS-TRIAL-KEY"

REMOTE_LICENSE_URL = (
    "https://raw.githubusercontent.com/potapiza/moocs-license-server/refs/heads/main/licenses.json"
)


@dataclass(frozen=True)
class LicenseStatus:
    """License status."""

    active: bool
    message: str
    plan: str | None = None
    expires_at: datetime | None = None


def hash_key(key: str) -> str:
    """Return SHA-256 hash of a license key."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def fetch_remote_licenses(url: str = REMOTE_LICENSE_URL) -> dict[str, Any]:
    """Fetch remote license manifest."""
    if not url:
        raise ValueError("Remote license URL is not configured.")

    response = httpx.get(url, timeout=10.0)
    response.raise_for_status()

    data = response.json()

    if not isinstance(data, dict):
        raise ValueError("Remote license manifest must be a JSON object.")

    return data


def find_remote_license(
    key_hash: str,
    manifest: dict[str, Any],
) -> dict[str, Any] | None:
    """Find license record by key hash."""
    licenses = manifest.get("licenses")

    if not isinstance(licenses, list):
        return None

    for item in licenses:
        if not isinstance(item, dict):
            continue

        if item.get("key_hash") == key_hash:
            return item

    return None


def activate_license(key: str) -> LicenseStatus:
    """Activate a license key."""
    cleaned_key = key.strip()

    if cleaned_key == DEV_KEY:
        status = LicenseStatus(
            active=True,
            message="開発用ライセンスは有効です。",
            plan="dev",
            expires_at=None,
        )
        save_license(status, cleaned_key)
        return status

    if cleaned_key == TRIAL_KEY:
        status = LicenseStatus(
            active=True,
            message="トライアルライセンスは有効です。",
            plan="trial",
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
        save_license(status, cleaned_key)
        return status

    key_hash = "sha256:" + hash_key(cleaned_key)

    try:
        manifest = fetch_remote_licenses()
    except httpx.HTTPError:
        return LicenseStatus(
            active=False,
            message="ライセンス情報を取得できませんでした。ネットワーク接続を確認してください。",
        )
    except ValueError:
        return LicenseStatus(
            active=False,
            message="ライセンス情報の形式が正しくありません。",
        )

    record = find_remote_license(key_hash, manifest)

    if record is None:
        return LicenseStatus(
            active=False,
            message="ライセンスキーが無効です。",
        )

    if record.get("revoked") is True:
        return LicenseStatus(
            active=False,
            message="このライセンスキーは無効化されています。",
        )

    plan = record.get("plan")
    expires_at = parse_datetime(record.get("expires_at"))

    if expires_at is not None and datetime.now(UTC) > expires_at:
        return LicenseStatus(
            active=False,
            message="ライセンスの有効期限が切れています。",
            plan=str(plan) if plan else None,
            expires_at=expires_at,
        )

    status = LicenseStatus(
        active=True,
        message="ライセンスは有効です。",
        plan=str(plan) if plan else None,
        expires_at=expires_at,
    )

    save_license(status, cleaned_key)
    return status


def get_license_status() -> LicenseStatus:
    """Return current saved license status."""
    data = store.load_json(store.get_license_file())

    if not data:
        return LicenseStatus(
            active=False,
            message="ライセンスは未設定です。",
        )

    plan = data.get("plan")
    expires_at_raw = data.get("expires_at")

    expires_at = parse_datetime(expires_at_raw)

    if expires_at is not None and datetime.now(UTC) > expires_at:
        return LicenseStatus(
            active=False,
            message="ライセンスの有効期限が切れています。",
            plan=str(plan) if plan else None,
            expires_at=expires_at,
        )

    return LicenseStatus(
        active=True,
        message="ライセンスは有効です。",
        plan=str(plan) if plan else None,
        expires_at=expires_at,
    )


def save_license(status: LicenseStatus, key: str) -> None:
    """Save license status without storing raw key."""
    data: dict[str, Any] = {
        "key_hash": "sha256:" + hash_key(key),
        "plan": status.plan,
        "expires_at": status.expires_at.isoformat() if status.expires_at else None,
        "activated_at": datetime.now(UTC).isoformat(),
    }

    store.save_json(store.get_license_file(), data)


def clear_license() -> None:
    """Clear saved license."""
    store.delete_file(store.get_license_file())


def require_valid_license() -> None:
    """Raise PermissionError if license is invalid."""
    status = get_license_status()

    if not status.active:
        raise PermissionError(status.message)


def parse_datetime(value: object) -> datetime | None:
    """Parse ISO datetime string."""
    if value is None:
        return None

    if not isinstance(value, str):
        return None

    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None
