"""Google SAML authentication through the INIAD identity provider."""

import html
import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup, Tag

GOOGLE_SAML_START_URL = (
    "https://accounts.google.com/samlredirect?domain=iniad.org"
)
GOOGLE_ACCOUNT_URL = "https://myaccount.google.com/"
META_REFRESH_URL_PATTERN = re.compile(
    r"(?:^|;)\s*url\s*=\s*(?:['\"])?([^'\";]+)",
    re.IGNORECASE,
)


class GoogleSamlAuthenticationError(RuntimeError):
    """Raised when the INIAD-backed Google SAML flow cannot complete."""


def authenticate_google_saml(
    client: httpx.Client,
    username: str,
    password: str,
    *,
    embed_url: str | None = None,
) -> None:
    """Authenticate Google using INIAD credentials and a shared cookie jar."""
    try:
        response = _get(client, GOOGLE_SAML_START_URL)
        signin_form = _select_form(response, "form.form-signin", required=False)

        if signin_form is not None:
            signin_url = _form_action(response, signin_form)
            _require_allowed_url(signin_url, allow_google=False)
            response = _post(
                client,
                signin_url,
                {
                    "username": username,
                    "password": password,
                },
            )
            if "Invalid username or password." in response.text:
                raise GoogleSamlAuthenticationError(
                    "Google SAML認証に失敗しました。INIAD IDまたはパスワードを確認してください。"
                )

        response = _post_named_form(
            client,
            response,
            form_name="saml-post-binding",
            field_names=("SAMLResponse", "RelayState"),
        )
        response = _post_named_form(
            client,
            response,
            form_name="hiddenpost",
            field_names=("RelayState", "SAMLResponse", "trampoline"),
        )

        continue_url = _continue_url(response)
        _require_allowed_url(continue_url)
        response = _get(client, continue_url)

        refresh_url = _meta_refresh_url(response)
        _require_allowed_url(refresh_url)
        response = _get(client, refresh_url)

        if _is_google_account_response(response):
            return

        if embed_url is not None and _verify_embed(client, embed_url):
            return

        account_response = _get(client, GOOGLE_ACCOUNT_URL)
        if not _is_google_account_response(account_response):
            raise GoogleSamlAuthenticationError(
                "Google SAML認証の完了を確認できませんでした。"
            )
    except GoogleSamlAuthenticationError:
        raise
    except httpx.TimeoutException as error:
        raise GoogleSamlAuthenticationError(
            "Google SAML認証の通信がタイムアウトしました。"
        ) from error
    except httpx.RequestError as error:
        raise GoogleSamlAuthenticationError(
            "Google SAML認証の通信に失敗しました。"
        ) from error
    except httpx.HTTPStatusError as error:
        raise GoogleSamlAuthenticationError(
            f"Google SAML認証でHTTPエラーが発生しました（HTTP {error.response.status_code}）。"
        ) from error


def _post_named_form(
    client: httpx.Client,
    response: httpx.Response,
    *,
    form_name: str,
    field_names: tuple[str, ...],
) -> httpx.Response:
    form = _select_form(response, f'form[name="{form_name}"]')
    if form is None:
        raise AssertionError("required form selection returned None")

    action_url = _form_action(response, form)
    _require_allowed_url(action_url)
    data = {field_name: _form_value(form, field_name) for field_name in field_names}
    return _post(client, action_url, data)


def _select_form(
    response: httpx.Response,
    selector: str,
    *,
    required: bool = True,
) -> Tag | None:
    soup = BeautifulSoup(response.text, "html.parser")
    form = soup.select_one(selector)
    if isinstance(form, Tag):
        return form
    if required:
        raise GoogleSamlAuthenticationError(
            "Google SAML認証に必要なフォームが見つかりませんでした。"
        )
    return None


def _form_action(response: httpx.Response, form: Tag) -> str:
    action = form.get("action")
    if not isinstance(action, str) or not action.strip():
        raise GoogleSamlAuthenticationError(
            "Google SAML認証フォームの送信先が見つかりませんでした。"
        )
    return _resolve_url(response, action)


def _form_value(form: Tag, field_name: str) -> str:
    field = form.select_one(f'input[name="{field_name}"]')
    if not isinstance(field, Tag):
        raise GoogleSamlAuthenticationError(
            "Google SAML認証フォームに必要な項目がありませんでした。"
        )
    value = field.get("value")
    if not isinstance(value, str) or not value:
        raise GoogleSamlAuthenticationError(
            "Google SAML認証フォームに必要な項目がありませんでした。"
        )
    return value


def _continue_url(response: httpx.Response) -> str:
    soup = BeautifulSoup(response.text, "html.parser")
    link = soup.select_one(
        'a#continue[href], a[name="continue"][href], a[href]'
    )
    if not isinstance(link, Tag):
        raise GoogleSamlAuthenticationError(
            "Google SAML認証の続行リンクが見つかりませんでした。"
        )
    href = link.get("href")
    if not isinstance(href, str) or not href:
        raise GoogleSamlAuthenticationError(
            "Google SAML認証の続行リンクが見つかりませんでした。"
        )
    return _resolve_url(response, html.unescape(href))


def _meta_refresh_url(response: httpx.Response) -> str:
    soup = BeautifulSoup(response.text, "html.parser")
    meta = soup.find(
        "meta",
        attrs={
            "http-equiv": lambda value: (
                isinstance(value, str) and value.lower() == "refresh"
            )
        },
    )
    if not isinstance(meta, Tag):
        raise GoogleSamlAuthenticationError(
            "Google SAML認証の最終遷移先が見つかりませんでした。"
        )

    content = meta.get("content")
    if not isinstance(content, str):
        raise GoogleSamlAuthenticationError(
            "Google SAML認証の最終遷移先が見つかりませんでした。"
        )

    match = META_REFRESH_URL_PATTERN.search(content)
    if match is None:
        raise GoogleSamlAuthenticationError(
            "Google SAML認証の最終遷移先が見つかりませんでした。"
        )
    return _resolve_url(response, html.unescape(match.group(1).strip()))


def _resolve_url(response: httpx.Response, target: str) -> str:
    return urljoin(str(response.url), target)


def _require_allowed_url(url: str, *, allow_google: bool = True) -> None:
    parsed = urlparse(url)
    host = parsed.hostname
    if (
        parsed.scheme != "https"
        or host is None
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port is not None
    ):
        raise GoogleSamlAuthenticationError(
            "Google SAML認証で許可されていない送信先が指定されました。"
        )

    normalized_host = host.lower()
    is_iniad = normalized_host == "iniad.org" or normalized_host.endswith(
        ".iniad.org"
    )
    is_google = normalized_host == "google.com" or normalized_host.endswith(
        ".google.com"
    )
    if not is_iniad and not (allow_google and is_google):
        raise GoogleSamlAuthenticationError(
            "Google SAML認証で許可されていない送信先が指定されました。"
        )


def _is_google_account_response(response: httpx.Response) -> bool:
    return (
        response.status_code == 200
        and response.url.host == "myaccount.google.com"
    )


def _verify_embed(client: httpx.Client, embed_url: str) -> bool:
    parsed = urlparse(embed_url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "docs.google.com"
        or parsed.port is not None
        or parsed.username is not None
        or parsed.password is not None
    ):
        raise GoogleSamlAuthenticationError(
            "Google SAML認証の確認用URLが許可されていません。"
        )

    response = _get(client, embed_url)
    content_type = response.headers.get("content-type", "").lower()
    return response.status_code == 200 and (
        "text/html" in content_type or "application/xhtml+xml" in content_type
    )


def _get(client: httpx.Client, url: str) -> httpx.Response:
    response = client.get(url, follow_redirects=True)
    response.raise_for_status()
    return response


def _post(
    client: httpx.Client,
    url: str,
    data: dict[str, str],
) -> httpx.Response:
    response = client.post(url, data=data, follow_redirects=True)
    response.raise_for_status()
    return response
