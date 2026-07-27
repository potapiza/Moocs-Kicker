"""Google-only cookie session storage and import."""

import json
import math
import os
import re
import stat
import tempfile
import time
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from http.cookiejar import Cookie, CookieJar
from pathlib import Path
from typing import Any

import httpx

from moocs_cli import store
from moocs_cli.errors import (
    GoogleSessionFormatError,
    GoogleSessionPermissionError,
)

GOOGLE_SESSION_SCHEMA_VERSION = 1
GOOGLE_SESSION_PROVIDER = "google"
MAX_IMPORT_SIZE = 5 * 1024 * 1024
VALIDATION_STATES = {
    "not_checked",
    "valid",
    "authentication_required",
    "error",
}
COOKIE_NAME_PATTERN = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")


@dataclass(frozen=True)
class GoogleCookieRecord:
    """Validated Google cookie record."""

    name: str
    value: str
    domain: str
    path: str
    expires_at: float | None
    secure: bool
    http_only: bool


@dataclass(frozen=True)
class GoogleAuthStatus:
    """Secret-free Google authentication status."""

    configured: bool
    valid_cookie_count: int
    nearest_expiry: str | None
    last_validation: str | None


def is_google_cookie_domain(domain: str) -> bool:
    """Return whether a cookie domain can apply to Google."""
    normalized = domain.lstrip(".").lower()
    return normalized == "google.com" or normalized.endswith(".google.com")


def load_google_cookies() -> httpx.Cookies:
    """Load valid cookies from the Google-only session store."""
    cookies = httpx.Cookies()

    for record in load_google_cookie_records():
        cookies.jar.set_cookie(_to_cookie(record))

    return cookies


def load_google_cookie_records() -> list[GoogleCookieRecord]:
    """Load and validate non-expired Google cookie records."""
    data = _load_google_session_data()
    if not data:
        return []

    records = _parse_session_records(data)
    now = time.time()
    return [
        record
        for record in records
        if record.expires_at is None or record.expires_at > now
    ]


def get_google_auth_status() -> GoogleAuthStatus:
    """Return Google session status without exposing identifiers or cookies."""
    path = store.get_google_session_file()
    if not path.is_file():
        return GoogleAuthStatus(
            configured=False,
            valid_cookie_count=0,
            nearest_expiry=None,
            last_validation=None,
        )

    data = _load_google_session_data()
    records = load_google_cookie_records()
    expiries = [
        record.expires_at for record in records if record.expires_at is not None
    ]
    nearest_expiry = (
        datetime.fromtimestamp(min(expiries), UTC).isoformat() if expiries else None
    )

    validation = data.get("last_validation")
    last_validation = None
    if isinstance(validation, dict):
        status = validation.get("status")
        if isinstance(status, str) and status in VALIDATION_STATES:
            last_validation = status

    return GoogleAuthStatus(
        configured=True,
        valid_cookie_count=len(records),
        nearest_expiry=nearest_expiry,
        last_validation=last_validation,
    )


def import_google_cookie_file(source: Path) -> GoogleAuthStatus:
    """Import a JSON or Netscape cookie file into the Google-only store."""
    text = _read_import_file(source)
    stripped = text.lstrip()

    if source.suffix.lower() == ".json" or stripped.startswith("{"):
        records = _parse_json_import(text)
    elif _has_netscape_header(text):
        records = _parse_netscape_import(text)
    else:
        raise GoogleSessionFormatError(
            "Google CookieファイルはJSONまたはNetscape形式で指定してください。"
        )

    if not records:
        raise GoogleSessionFormatError(
            "Google CookieファイルにCookieレコードがありません。"
        )

    save_google_cookie_records(records)
    return get_google_auth_status()


def save_google_cookie_jar(
    cookies: CookieJar,
    *,
    validation_status: str = "valid",
) -> None:
    """Save only non-expired Google cookies from a shared authentication jar."""
    if validation_status not in VALIDATION_STATES:
        raise GoogleSessionFormatError(
            "Googleセッションの検証状態が正しくありません。"
        )

    now = time.time()
    records = [
        GoogleCookieRecord(
            name=cookie.name,
            value=cookie.value,
            domain=cookie.domain,
            path=cookie.path or "/",
            expires_at=float(cookie.expires) if cookie.expires is not None else None,
            secure=cookie.secure,
            http_only=any(
                str(key).lower() == "httponly"
                for key in getattr(cookie, "_rest", {})
            ),
        )
        for cookie in cookies
        if (
            isinstance(cookie.value, str)
            and is_google_cookie_domain(cookie.domain)
            and (cookie.expires is None or cookie.expires > now)
        )
    ]
    if not records:
        raise GoogleSessionFormatError(
            "Google SAML認証後の有効なGoogle Cookieを取得できませんでした。"
        )

    save_google_cookie_records(
        records,
        validation_status=validation_status,
    )


def save_google_cookie_records(
    records: list[GoogleCookieRecord],
    *,
    validation_status: str = "not_checked",
) -> None:
    """Atomically save validated Google cookie records with private permissions."""
    if validation_status not in VALIDATION_STATES:
        raise GoogleSessionFormatError(
            "Googleセッションの検証状態が正しくありません。"
        )

    validated = [_validate_record(asdict(record)) for record in records]
    checked_at = (
        datetime.now(UTC).isoformat()
        if validation_status != "not_checked"
        else None
    )
    data = {
        "schema_version": GOOGLE_SESSION_SCHEMA_VERSION,
        "provider": GOOGLE_SESSION_PROVIDER,
        "saved_at": datetime.now(UTC).isoformat(),
        "cookies": [asdict(record) for record in validated],
        "last_validation": {
            "status": validation_status,
            "checked_at": checked_at,
        },
    }
    _save_private_json_atomic(store.get_google_session_file(), data)


def clear_google_auth() -> None:
    """Delete only the Google session file, if present."""
    try:
        path = store.get_google_session_file()
        if path.exists():
            path.unlink()
    except OSError as error:
        raise GoogleSessionPermissionError(
            "Googleセッションを削除できませんでした。保存先の権限を確認してください。"
        ) from error


def _load_google_session_data() -> dict[str, Any]:
    path = store.get_google_session_file()
    if not path.is_file():
        return {}

    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise GoogleSessionFormatError(
            "保存済みGoogleセッションを読み取れませんでした。"
        ) from error

    if not isinstance(data, dict):
        raise GoogleSessionFormatError(
            "保存済みGoogleセッションの形式が正しくありません。"
        )

    if (
        data.get("schema_version") != GOOGLE_SESSION_SCHEMA_VERSION
        or data.get("provider") != GOOGLE_SESSION_PROVIDER
    ):
        raise GoogleSessionFormatError(
            "保存済みGoogleセッションの形式またはバージョンに対応していません。"
        )

    return data


def _parse_session_records(data: dict[str, Any]) -> list[GoogleCookieRecord]:
    cookies = data.get("cookies")
    if not isinstance(cookies, list):
        raise GoogleSessionFormatError(
            "保存済みGoogleセッションにCookieレコードがありません。"
        )

    return [_validate_record(item) for item in cookies]


def _parse_json_import(text: str) -> list[GoogleCookieRecord]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise GoogleSessionFormatError(
            "Google Cookie JSONの形式が正しくありません。"
        ) from error

    if not isinstance(data, dict):
        raise GoogleSessionFormatError(
            "Google Cookie JSONはオブジェクト形式で指定してください。"
        )

    if (
        data.get("schema_version") != GOOGLE_SESSION_SCHEMA_VERSION
        or data.get("provider") != GOOGLE_SESSION_PROVIDER
    ):
        raise GoogleSessionFormatError(
            "Google Cookie JSONのproviderまたはschema_versionが正しくありません。"
        )

    return _parse_session_records(data)


def _parse_netscape_import(text: str) -> list[GoogleCookieRecord]:
    records: list[GoogleCookieRecord] = []

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        http_only = False
        if stripped.startswith("#HttpOnly_"):
            stripped = stripped.removeprefix("#HttpOnly_")
            http_only = True
        elif stripped.startswith("#"):
            continue

        fields = stripped.split("\t", 6)
        if len(fields) != 7:
            raise GoogleSessionFormatError(
                "Netscape Cookieファイルの形式が正しくありません。"
            )

        domain, include_subdomains, path, secure_text, expiry_text, name, value = fields
        if include_subdomains.upper() not in {"TRUE", "FALSE"}:
            raise GoogleSessionFormatError(
                "Netscape Cookieファイルの形式が正しくありません。"
            )

        secure = _parse_boolean(secure_text)

        try:
            expiry_number = float(expiry_text)
        except ValueError as error:
            raise GoogleSessionFormatError(
                "Netscape Cookieファイルの期限情報が正しくありません。"
            ) from error

        expires_at = None if expiry_number == 0 else expiry_number
        records.append(
            _validate_record(
                {
                    "name": name,
                    "value": value,
                    "domain": domain,
                    "path": path,
                    "expires_at": expires_at,
                    "secure": secure,
                    "http_only": http_only,
                }
            )
        )

    if not records:
        raise GoogleSessionFormatError(
            "Netscape CookieファイルにCookieレコードがありません。"
        )

    return records


def _validate_record(item: object) -> GoogleCookieRecord:
    if not isinstance(item, dict):
        raise GoogleSessionFormatError(
            "Google Cookieレコードの形式が正しくありません。"
        )

    required_fields = {
        "name",
        "value",
        "domain",
        "path",
        "expires_at",
        "secure",
        "http_only",
    }
    if not required_fields.issubset(item):
        raise GoogleSessionFormatError(
            "Google Cookieレコードに必要な項目がありません。"
        )

    name = item.get("name")
    value = item.get("value")
    domain = item.get("domain")
    path = item.get("path")
    secure = item.get("secure")
    http_only = item.get("http_only")

    if (
        not isinstance(name, str)
        or not name
        or COOKIE_NAME_PATTERN.fullmatch(name) is None
        or not isinstance(value, str)
        or _contains_unsafe_cookie_characters(value)
        or not isinstance(domain, str)
        or not domain
        or not isinstance(path, str)
        or not path.startswith("/")
        or _contains_control_characters(path)
        or not isinstance(secure, bool)
        or not isinstance(http_only, bool)
    ):
        raise GoogleSessionFormatError(
            "Google Cookieレコードの値または型が正しくありません。"
        )

    if not is_google_cookie_domain(domain):
        raise GoogleSessionFormatError(
            "Google以外のドメインを含むCookieファイルはインポートできません。"
        )

    expires_at = _parse_expiry(item.get("expires_at"))
    return GoogleCookieRecord(
        name=name,
        value=value,
        domain=domain.lower(),
        path=path,
        expires_at=expires_at,
        secure=secure,
        http_only=http_only,
    )


def _parse_expiry(value: object) -> float | None:
    if value is None:
        return None

    if isinstance(value, bool):
        raise GoogleSessionFormatError(
            "Google Cookieレコードの期限情報が正しくありません。"
        )

    if isinstance(value, int | float):
        expiry = float(value)
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise GoogleSessionFormatError(
                "Google Cookieレコードの期限情報が正しくありません。"
            ) from error

        if parsed.tzinfo is None:
            raise GoogleSessionFormatError(
                "Google Cookieレコードの期限にはタイムゾーンが必要です。"
            )
        expiry = parsed.timestamp()
    else:
        raise GoogleSessionFormatError(
            "Google Cookieレコードの期限情報が正しくありません。"
        )

    if not math.isfinite(expiry) or expiry < 0:
        raise GoogleSessionFormatError(
            "Google Cookieレコードの期限情報が正しくありません。"
        )

    return expiry


def _parse_boolean(value: str) -> bool:
    normalized = value.upper()
    if normalized == "TRUE":
        return True
    if normalized == "FALSE":
        return False
    raise GoogleSessionFormatError(
        "Netscape Cookieファイルの真偽値が正しくありません。"
    )


def _contains_unsafe_cookie_characters(value: str) -> bool:
    return ";" in value or _contains_control_characters(value)


def _contains_control_characters(value: str) -> bool:
    return any(ord(character) < 0x20 or ord(character) == 0x7F for character in value)


def _has_netscape_header(text: str) -> bool:
    return any(
        "Netscape HTTP Cookie File" in line
        for line in text.splitlines()[:5]
        if line.startswith("#")
    )


def _read_import_file(source: Path) -> str:
    try:
        if not source.is_file() or source.stat().st_size > MAX_IMPORT_SIZE:
            raise GoogleSessionFormatError(
                "Google Cookieファイルが存在しないか、サイズ上限を超えています。"
            )
        return source.read_text(encoding="utf-8-sig")
    except GoogleSessionFormatError:
        raise
    except (OSError, UnicodeError) as error:
        raise GoogleSessionFormatError(
            "Google Cookieファイルを読み取れませんでした。"
        ) from error


def _save_private_json_atomic(path: Path, data: dict[str, Any]) -> None:
    temporary_path: Path | None = None

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(path.parent, stat.S_IRWXU)

        descriptor, temporary_name = tempfile.mkstemp(
            dir=path.parent,
            prefix=".session.",
            suffix=".tmp",
        )
        temporary_path = Path(temporary_name)

        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())

        os.chmod(temporary_path, stat.S_IRUSR | stat.S_IWUSR)
        os.replace(temporary_path, path)
        temporary_path = None
    except OSError as error:
        if temporary_path is not None:
            with suppress(OSError):
                temporary_path.unlink(missing_ok=True)
        raise GoogleSessionPermissionError(
            "Googleセッションを安全に保存できませんでした。保存先の権限を確認してください。"
        ) from error


def _to_cookie(record: GoogleCookieRecord) -> Cookie:
    return Cookie(
        version=0,
        name=record.name,
        value=record.value,
        port=None,
        port_specified=False,
        domain=record.domain,
        domain_specified=True,
        domain_initial_dot=record.domain.startswith("."),
        path=record.path,
        path_specified=True,
        secure=record.secure,
        expires=int(record.expires_at) if record.expires_at is not None else None,
        discard=record.expires_at is None,
        comment=None,
        comment_url=None,
        rest={"HttpOnly": None} if record.http_only else {},
        rfc2109=False,
    )
