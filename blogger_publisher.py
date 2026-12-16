"""
Publish posts with the Blogger API v3 and Google OAuth 2.0.

This uses Google's REST API directly with the requests library. That keeps the
project easy to install and avoids native Google SDK dependencies.

The first local run opens a browser and saves token.json.
Later runs reuse and automatically refresh that token.
In GitHub Actions there is no browser, so TOKEN_JSON must be provided.
"""

import json
import logging
import os
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests

import config

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
BLOGGER_API = "https://www.googleapis.com/blogger/v3"
SCOPE = config.BLOGGER_SCOPE
AUTH_TIMEOUT_SECONDS = 300
TOKEN_TIMEOUT_SECONDS = 30


class BloggerPublishError(RuntimeError):
    """Raised when Blogger cannot accept the post."""


class OAuthError(BloggerPublishError):
    """Raised when Google login or token refresh fails."""


def _read_client_secret() -> dict:
    """Read the Desktop OAuth client downloaded from Google Cloud."""
    if not config.CLIENT_SECRET_FILE.exists():
        raise OAuthError(
            "client_secret.json was not found. Download the Desktop app OAuth "
            "client JSON from Google Cloud Console and save it in this folder."
        )

    try:
        data = json.loads(config.CLIENT_SECRET_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OAuthError(f"Could not read client_secret.json: {exc}") from exc

    block = data.get("installed") or data.get("web")
    if not isinstance(block, dict) or not block.get("client_id") or not block.get("client_secret"):
        raise OAuthError(
            "client_secret.json is not a valid Desktop OAuth client file. "
            "It should contain an 'installed' section with client_id and client_secret."
        )

    return {
        "client_id": block["client_id"],
        "client_secret": block["client_secret"],
        "auth_uri": block.get("auth_uri") or AUTH_URL,
        "token_uri": block.get("token_uri") or TOKEN_URL,
    }


def _save_token(token_data: dict) -> None:
    try:
        config.TOKEN_FILE.write_text(
            json.dumps(token_data, indent=2) + "\n",
            encoding="utf-8",
        )
        if os.name != "nt":
            os.chmod(config.TOKEN_FILE, 0o600)
        logging.info("Google OAuth token saved to token.json.")
    except OSError as exc:
        logging.warning("Could not save token.json: %s", exc)


def _read_token() -> dict | None:
    if not config.TOKEN_FILE.exists():
        return None
    try:
        data = json.loads(config.TOKEN_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logging.warning("Could not read token.json: %s", exc)
        return None
    return data if isinstance(data, dict) else None


def _token_from_env() -> dict | None:
    """Build token data from .env when token.json is not available."""
    if not (
        config.GOOGLE_CLIENT_ID
        and config.GOOGLE_CLIENT_SECRET
        and config.GOOGLE_REFRESH_TOKEN
    ):
        return None
    return {
        "token": "",
        "refresh_token": config.GOOGLE_REFRESH_TOKEN,
        "client_id": config.GOOGLE_CLIENT_ID,
        "client_secret": config.GOOGLE_CLIENT_SECRET,
        "token_uri": TOKEN_URL,
        "scopes": [SCOPE],
    }


def _token_is_valid(token_data: dict | None) -> bool:
    if not token_data or not token_data.get("token"):
        return False
    expiry = token_data.get("expiry")
    if not expiry:
        return True
    try:
        expires_at = datetime.fromisoformat(str(expiry).replace("Z", "+00:00"))
    except ValueError:
        return False
    return expires_at > datetime.now(timezone.utc) + timedelta(seconds=60)


def _post_token(data: dict) -> dict:
    """POST to Google's token endpoint, retrying only temporary failures."""
    last_error = None
    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            response = requests.post(
                TOKEN_URL,
                data=data,
                timeout=TOKEN_TIMEOUT_SECONDS,
            )
        except requests.RequestException as exc:
            last_error = exc
        else:
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError as exc:
                    raise OAuthError("Google returned an invalid token response.") from exc

            if response.status_code in (429, 500, 502, 503, 504):
                last_error = OAuthError(
                    f"Google token server temporary error {response.status_code}."
                )
            else:
                try:
                    detail = response.json()
                    message = detail.get("error_description") or detail.get("error") or ""
                except ValueError:
                    message = response.text[:200]
                raise OAuthError(
                    f"Google token request failed ({response.status_code}): {message}"
                )

        if attempt < config.MAX_RETRIES:
            wait = config.RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
            logging.warning(
                "Google token request failed (%s). Retry %d/%d in %.1fs...",
                last_error,
                attempt + 1,
                config.MAX_RETRIES,
                wait,
            )
            time.sleep(wait)

    raise OAuthError(f"Could not reach Google's token server: {last_error}")


def _interactive_login() -> dict:
    """Open the browser, catch the loopback redirect, and exchange the code."""
    client = _read_client_secret()
    result = {}

    class OAuthHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            params = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            for key in ("code", "error", "error_description"):
                if key in params:
                    result[key] = params[key][0]

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if "error" in result:
                message = "Google login failed. You can close this window."
            else:
                message = "Login received. You can close this window and return to the terminal."
            try:
                self.wfile.write(
                    f"<html><body><h2>{message}</h2></body></html>".encode("utf-8")
                )
            except OSError:
                pass
            threading.Thread(target=self.server.shutdown, daemon=True).start()

        def log_message(self, format, *args):  # noqa: A002 - match base class
            pass

    server = HTTPServer(("127.0.0.1", 0), OAuthHandler)
    redirect_uri = f"http://127.0.0.1:{server.server_port}/"
    auth_params = {
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
    }
    auth_url = client["auth_uri"] + "?" + urllib.parse.urlencode(auth_params)

    logging.info("Opening your browser for Google login (first run only)...")
    logging.info("If it does not open, visit this URL manually:\n%s", auth_url)
    try:
        webbrowser.open(auth_url)
    except Exception:  # noqa: BLE001 - the printed URL is enough
        pass

    timer = threading.Timer(AUTH_TIMEOUT_SECONDS, server.shutdown)
    timer.daemon = True
    timer.start()
    try:
        server.serve_forever()
    finally:
        timer.cancel()
        server.server_close()

    if "error" in result:
        detail = result.get("error_description") or result["error"]
        raise OAuthError(f"Google login failed: {detail}")
    if "code" not in result:
        raise OAuthError(
            "Google login timed out. Run the command again and finish the login "
            "in the browser within 5 minutes."
        )

    payload = _post_token(
        {
            "code": result["code"],
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
    )
    access_token = payload.get("access_token")
    refresh_token = payload.get("refresh_token")
    if not access_token:
        raise OAuthError("Google did not return an access token.")

    expires_in = int(payload.get("expires_in", 3600))
    token_data = {
        "token": access_token,
        "refresh_token": refresh_token or "",
        "token_uri": client["token_uri"],
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "scopes": [SCOPE],
        "expiry": (
            datetime.now(timezone.utc) + timedelta(seconds=expires_in)
        ).isoformat(),
    }
    _save_token(token_data)

    if not refresh_token:
        logging.warning(
            "Google did not return a refresh token. A later run may ask you to "
            "log in again. Revoke the app's access and run again if this keeps happening."
        )

    return token_data


def _refresh_token(token_data: dict) -> dict:
    """Use the saved refresh token to get a new access token."""
    refresh_token = token_data.get("refresh_token")
    if not refresh_token:
        raise OAuthError("token.json has no refresh_token. Please log in again.")

    client_id = token_data.get("client_id")
    client_secret = token_data.get("client_secret")
    if not client_id or not client_secret:
        client = _read_client_secret()
        client_id = client_id or client["client_id"]
        client_secret = client_secret or client["client_secret"]

    payload = _post_token(
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
    )
    access_token = payload.get("access_token")
    if not access_token:
        raise OAuthError("Google did not return a refreshed access token.")

    expires_in = int(payload.get("expires_in", 3600))
    token_data["token"] = access_token
    token_data["expiry"] = (
        datetime.now(timezone.utc) + timedelta(seconds=expires_in)
    ).isoformat()
    if payload.get("refresh_token"):
        token_data["refresh_token"] = payload["refresh_token"]
    token_data.setdefault("scopes", [SCOPE])
    token_data.setdefault("token_uri", TOKEN_URL)
    _save_token(token_data)
    return token_data


def get_access_token() -> str:
    """Public helper for refreshing the Google login from a terminal."""
    return _get_access_token()


def _get_access_token() -> str:
    """Return a usable access token, logging in or refreshing when needed."""
    token_data = _read_token() or _token_from_env()
    if _token_is_valid(token_data):
        return token_data["token"]

    if token_data and token_data.get("refresh_token"):
        try:
            logging.info("Refreshing Google OAuth token...")
            token_data = _refresh_token(token_data)
            return token_data["token"]
        except OAuthError as exc:
            if os.getenv("CI"):
                raise
            logging.warning("Could not refresh the Google token: %s", exc)

    if os.getenv("CI"):
        raise OAuthError(
            "Google OAuth token is missing or invalid in GitHub Actions. "
            "Run the project once locally to create token.json, then update "
            "the TOKEN_JSON repository secret."
        )

    token_data = _interactive_login()
    return token_data["token"]


def _api_error(response: requests.Response) -> str:
    status = response.status_code
    try:
        payload = response.json()
        error = payload.get("error", {})
        message = error.get("message") if isinstance(error, dict) else str(error)
    except ValueError:
        message = response.text[:300]

    if status == 401:
        return "Google login is invalid or expired. Delete token.json and log in again."
    if status == 403:
        return (
            "Google denied permission (403). Make sure the Blogger API is enabled "
            "and the logged-in account can edit this blog."
        )
    if status == 404:
        return f"Blog with BLOG_ID {config.BLOG_ID!r} was not found (404). Check BLOG_ID in .env."
    return f"Blogger API error ({status}): {message or response.text[:300]}"


IST = timezone(timedelta(hours=5, minutes=30))


def _date_in_ist(value: str | None):
    """Convert a Blogger RFC3339 timestamp into an IST calendar date."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(IST).date()


def has_live_post_today_ist() -> bool:
    """
    Return True if Blogger already has a live post published today (IST).

    OAuth errors are raised so a broken login is reported clearly. Network or
    API problems return False so the normal publish flow can still be tried.
    """
    if not config.BLOG_ID:
        return False

    access_token = _get_access_token()
    try:
        response = requests.get(
            f"{BLOGGER_API}/blogs/{config.BLOG_ID}/posts",
            params={
                "status": "live",
                "maxResults": 10,
                "fetchBodies": "false",
                "fetchImages": "false",
            },
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=config.REQUEST_TIMEOUT,
        )
    except requests.RequestException as exc:
        logging.warning("Could not check today's published posts: %s", exc)
        return False

    if response.status_code >= 400:
        logging.warning(
            "Could not check today's published posts: %s", _api_error(response)
        )
        return False

    try:
        items = response.json().get("items", [])
    except (ValueError, AttributeError):
        return False

    today = datetime.now(IST).date()
    for item in items:
        if _date_in_ist(item.get("published")) == today:
            return True
    return False


def _publish_request(access_token: str, title: str, html: str, labels: list[str], draft: bool):
    url = f"{BLOGGER_API}/blogs/{config.BLOG_ID}/posts"
    params = {"isDraft": "true"} if draft else {}
    return requests.post(
        url,
        params=params,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json={
            "title": title,
            "content": html,
            "labels": labels,
        },
        timeout=config.REQUEST_TIMEOUT,
    )


def publish_post(title: str, html: str, labels: list[str], draft: bool = False) -> str:
    """Create a Blogger post (or draft) and return its URL."""
    if not config.BLOG_ID:
        raise BloggerPublishError("BLOG_ID is missing in .env")

    access_token = _get_access_token()
    refreshed_once = False
    last_error = None

    for attempt in range(1, config.MAX_RETRIES + 1):
        try:
            logging.info(
                "Publishing %s to Blogger (attempt %d/%d)...",
                "draft" if draft else "post",
                attempt,
                config.MAX_RETRIES,
            )
            response = _publish_request(access_token, title, html, labels, draft)
        except requests.RequestException as exc:
            last_error = exc
            if attempt < config.MAX_RETRIES:
                wait = config.RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
                logging.warning(
                    "Network error while publishing (%s). Retrying in %.1fs...",
                    exc,
                    wait,
                )
                time.sleep(wait)
                continue
            break

        if response.status_code == 401 and not refreshed_once:
            logging.warning("Google rejected the access token. Refreshing it once...")
            token_data = _read_token() or _token_from_env()
            if token_data and token_data.get("refresh_token"):
                access_token = _refresh_token(token_data)["token"]
            elif os.getenv("CI"):
                raise OAuthError(
                    "Google rejected the access token in GitHub Actions. "
                    "Update the TOKEN_JSON secret with a fresh token.json."
                )
            else:
                access_token = _interactive_login()["token"]
            refreshed_once = True
            continue

        if response.status_code in (429, 500, 502, 503, 504) and attempt < config.MAX_RETRIES:
            last_error = BloggerPublishError(
                f"Blogger temporary error {response.status_code}."
            )
            wait = config.RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1))
            logging.warning(
                "Blogger temporary error %s. Retrying in %.1fs...",
                response.status_code,
                wait,
            )
            time.sleep(wait)
            continue

        if response.status_code >= 400:
            raise BloggerPublishError(_api_error(response))

        try:
            result = response.json()
        except ValueError as exc:
            raise BloggerPublishError("Blogger returned an invalid JSON response.") from exc

        post_url = result.get("url") or result.get("selfLink") or ""
        if not post_url and result.get("id"):
            post_url = (
                f"https://www.blogger.com/blog/post/edit/"
                f"{config.BLOG_ID}/{result['id']}"
            )
        logging.info(
            "Blogger accepted the %s. Post id: %s",
            "draft" if draft else "post",
            result.get("id"),
        )
        return post_url

    raise BloggerPublishError(
        f"Could not publish after {config.MAX_RETRIES} attempts: {last_error}"
    )
