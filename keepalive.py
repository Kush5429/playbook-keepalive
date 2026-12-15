#!/usr/bin/env python3
"""
Playbook keep-alive.

Shows regular activity in a Playbook workspace so it is not flagged as
inactive. Each run:

  1. Resolves the workspace (organization) slug.
  2. Lists a page of assets and opens one of them (a "view").
  3. Adds a temporary tag to that asset, then removes it again
     (an "organize" action that leaves the asset exactly as it was).

Nothing is uploaded, moved, shared, published or deleted.

Environment:
  PLAYBOOK_TOKEN   required  API token from Playbook's Developer tab.
  PLAYBOOK_ORG     optional  Workspace slug. If unset, the only workspace
                             the token can see is used.
  PLAYBOOK_TAG     optional  Temporary tag name (default: claude-keepalive).

Uses only the Python standard library, so there is nothing to install.
Exits non-zero on failure, so GitHub emails you when a run fails.
"""

from __future__ import annotations

import datetime as dt
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

API_BASE = os.environ.get("PLAYBOOK_API_BASE", "https://api.playbook.com/v1")
USER_AGENT = "playbook-keepalive/1.0"
MAX_RETRIES = 3
TIMEOUT_SECONDS = 30


class PlaybookError(RuntimeError):
    """A request to the Playbook API failed in a way we should not retry."""


def log(message: str) -> None:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    print(f"[{stamp}] {message}", flush=True)


def request(
    token: str,
    method: str,
    path: str,
    query: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Call the Playbook API and return the decoded JSON body."""
    url = f"{API_BASE}{path}"
    if query:
        url = f"{url}?{urllib.parse.urlencode(query)}"

    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    if data is not None:
        headers["Content-Type"] = "application/json"

    for attempt in range(1, MAX_RETRIES + 1):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                raw = resp.read().decode("utf-8") or "{}"
                return json.loads(raw)
        except urllib.error.HTTPError as err:
            status = err.code
            if status == 401:
                raise PlaybookError(
                    "Playbook rejected the token (401). Create a new API token in "
                    "Playbook's Developer tab and update the PLAYBOOK_TOKEN secret."
                ) from None
            if status == 402:
                raise PlaybookError(
                    "Playbook's monthly API allowance is used up (402). "
                    "The next run after the reset should work."
                ) from None
            if status == 404:
                raise PlaybookError(f"Not found (404): {method} {path}") from None
            if status in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES:
                wait = _retry_after(err, default=5 * attempt)
                log(f"{method} {path} returned {status}; retrying in {wait}s")
                time.sleep(wait)
                continue
            raise PlaybookError(f"{method} {path} failed with HTTP {status}") from None
        except (urllib.error.URLError, http.client.HTTPException, OSError) as err:
            reason = getattr(err, "reason", None) or err.__class__.__name__
            if attempt < MAX_RETRIES:
                log(f"Network error ({reason}); retrying in {5 * attempt}s")
                time.sleep(5 * attempt)
                continue
            raise PlaybookError(f"Network error: {reason}") from None
        except json.JSONDecodeError:
            raise PlaybookError(f"{method} {path} returned a response that isn't JSON") from None

    raise PlaybookError(f"{method} {path} failed after {MAX_RETRIES} attempts")


def _retry_after(err: urllib.error.HTTPError, default: int) -> int:
    value = err.headers.get("Retry-After") if err.headers else None
    try:
        return max(1, min(int(value), 120)) if value else default
    except ValueError:
        return default


def resolve_org(token: str) -> str:
    configured = os.environ.get("PLAYBOOK_ORG", "").strip()
    if configured:
        return configured

    orgs = request(token, "GET", "/organizations", {"page": 1, "per_page": 50}).get("data") or []
    slugs = [o.get("slug") for o in orgs if o.get("slug")]
    if len(slugs) == 1:
        return slugs[0]
    if not slugs:
        raise PlaybookError("The token can't see any workspace.")
    raise PlaybookError(
        "The token can see more than one workspace. Set the PLAYBOOK_ORG "
        f"variable to one of: {', '.join(slugs)}"
    )


def pick_asset(token: str, org: str) -> dict[str, Any]:
    """Pick a different asset each week from the first page of assets."""
    assets = request(token, "GET", f"/{org}/assets", {"page": 1, "per_page": 50}).get("data") or []
    assets = [a for a in assets if a.get("token")]
    if not assets:
        raise PlaybookError("No assets found in the workspace.")
    week = dt.date.today().isocalendar()[1]
    return assets[week % len(assets)]


def touch_asset(token: str, org: str, asset: dict[str, Any], tag: str) -> None:
    asset_token = urllib.parse.quote(asset["token"], safe="")
    title = asset.get("title") or asset["token"]

    # View: read the asset's full record.
    detail = request(token, "GET", f"/{org}/assets/{asset_token}").get("data") or {}
    log(f"Viewed '{title}'")

    existing = detail.get("tags") or []
    if tag in existing:
        # Never remove a tag that was already there before this run.
        log(f"'{title}' already has the tag '{tag}'; leaving its tags unchanged")
        return

    # Organize: add a temporary tag, then take it off again.
    path = f"/{org}/assets/{asset_token}/change_tags"
    request(token, "POST", path, body={"add_tags": [tag], "remove_tags": []})
    log(f"Added tag '{tag}'")
    request(token, "POST", path, body={"add_tags": [], "remove_tags": [tag]})
    log(f"Removed tag '{tag}'")


def main() -> int:
    token = os.environ.get("PLAYBOOK_TOKEN", "").strip()
    if not token:
        log("PLAYBOOK_TOKEN is not set. Add it as a repository secret.")
        return 1
    tag = os.environ.get("PLAYBOOK_TAG", "").strip() or "claude-keepalive"

    try:
        org = resolve_org(token)
        log(f"Workspace: {org}")
        asset = pick_asset(token, org)
        touch_asset(token, org, asset, tag)
    except PlaybookError as err:
        log(f"FAILED: {err}")
        return 1

    log("Done. Activity recorded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
