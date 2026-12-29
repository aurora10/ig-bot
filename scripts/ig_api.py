#!/usr/bin/env python3
"""Instagram Graph API client.

  ig_api.py check                     verify token, permissions, account, quota
  ig_api.py token <short-user-token>  mint a long-lived Page token (no expiry)
"""
import argparse
import sys
import os
from datetime import datetime, timezone

import requests

from ig_common import (
    GRAPH_BASE, GRAPH_VERSION, RUPLOAD_BASE,
    env, die, log, load_accounts, save_accounts, atomic_write_json,
    redact_secrets,
)
from ig_common import accounts_path, get_account

REQUIRED_SCOPES = {
    "instagram_basic",
    "instagram_content_publish",
}


class ApiError(Exception):
    def __init__(self, message, code=None, subcode=None, fbtrace_id=None,
                 http_status=None, network=False, raw=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.subcode = subcode
        self.fbtrace_id = fbtrace_id
        self.http_status = http_status
        self.network = network
        self.raw = raw

    def retryable(self):
        if self.network:
            return True
        if self.http_status and self.http_status >= 500:
            return True
        # Meta rate-limit / transient throttling codes.
        return self.code in (4, 17, 32, 613, 80004)

    def __str__(self):
        bits = [self.message]
        if self.code is not None:
            bits.append(f"code={self.code}")
        if self.subcode is not None:
            bits.append(f"subcode={self.subcode}")
        return " ".join(bits)


def graph_url(path):
    return f"{GRAPH_BASE}/{GRAPH_VERSION}/{path.lstrip('/')}"


def rupload_url(uri_or_id):
    if str(uri_or_id).startswith("http"):
        return uri_or_id
    return f"{RUPLOAD_BASE}/ig-api-upload/{GRAPH_VERSION}/{str(uri_or_id).lstrip('/')}"


def _error_from_response(resp):
    try:
        data = resp.json()
    except ValueError:
        return ApiError(resp.text[:500] or f"HTTP {resp.status_code}",
                        http_status=resp.status_code, raw=resp.text)
    err = data.get("error") if isinstance(data, dict) else None
    if not err:
        return ApiError(f"HTTP {resp.status_code}: {resp.text[:300]}",
                        http_status=resp.status_code, raw=data)
    return ApiError(err.get("message", "unknown error"),
                    code=err.get("code"), subcode=err.get("error_subcode"),
                    fbtrace_id=err.get("fbtrace_id"),
                    http_status=resp.status_code, raw=data)


class Client:
    def __init__(self, token=None, timeout=60):
        self.token = token
        self.timeout = timeout
        self.session = requests.Session()

    def request(self, method, url, params=None, data=None, json_body=None,
                headers=None, timeout=None, auth_param=False):
        params = dict(params or {})
        hdrs = dict(headers or {})
        if auth_param and self.token:
            hdrs.setdefault("Authorization", f"Bearer {self.token}")
        try:
            resp = self.session.request(
                method, url, params=params, data=data, json=json_body,
                headers=hdrs, timeout=timeout or self.timeout,
            )
        except requests.RequestException as e:
            raise ApiError(f"network error: {redact_secrets(e)}", network=True) from e
        if resp.status_code >= 400:
            raise _error_from_response(resp)
        try:
            return resp.json()
        except ValueError:
            return {"raw": resp.text}


# ---- low-level API calls -------------------------------------------------

def debug_token(token, app_token):
    c = Client(token=app_token)
    return c.request("GET", graph_url("debug_token"),
                     params={"input_token": token}, auth_param=True)


def get_ig_user(account):
    c = Client(account["access_token"])
    return c.request("GET", graph_url(account["ig_user_id"]),
                     params={"fields": "id,username"}, auth_param=True)


def get_page_ig(page_id, token):
    c = Client(token)
    return c.request("GET", graph_url(page_id),
                     params={"fields": "instagram_business_account"}, auth_param=True)


def assigned_ig_accounts(account):
    """Instagram accounts assigned to a Business Integration System User token."""
    c = Client(account["access_token"])
    data = c.request("GET", graph_url("me/assigned_instagram_accounts"),
                     params={"fields": "id,username"}, auth_param=True)
    return data.get("data", [])


def quota(account):
    c = Client(account["access_token"])
    data = c.request("GET", graph_url(f"{account['ig_user_id']}/content_publishing_limit"),
                     params={"fields": "quota_usage"}, auth_param=True)
    arr = data.get("data", [])
    return arr[0].get("quota_usage", 0) if arr else 0


def create_image_container(account, image_url, caption=None, is_story=False):
    c = Client(account["access_token"])
    payload = {"image_url": image_url}
    if is_story:
        payload["media_type"] = "STORIES"
    elif caption:
        payload["caption"] = caption
    data = c.request("POST", graph_url(f"{account['ig_user_id']}/media"),
                     json_body=payload, auth_param=True)
    return data["id"]


def create_resumable_container(account, media_type, caption=None,
                               share_to_feed=True, thumb_offset_ms=None):
    c = Client(account["access_token"])
    payload = {"media_type": media_type, "upload_type": "resumable"}
    if caption:
        payload["caption"] = caption
    if media_type == "REELS":
        if share_to_feed:
            payload["share_to_feed"] = True
        if thumb_offset_ms is not None:
            payload["thumb_offset"] = int(thumb_offset_ms)
    return c.request("POST", graph_url(f"{account['ig_user_id']}/media"),
                     json_body=payload, auth_param=True)


def upload_video(account, container, file_path):
    uri = container.get("uri")
    url = rupload_url(uri if uri else container["id"])
    size = os.path.getsize(file_path)
    headers = {
        "Authorization": f"OAuth {account['access_token']}",
        "offset": "0",
        "file_size": str(size),
    }
    c = Client(account["access_token"])
    try:
        with open(file_path, "rb") as fh:
            resp = c.session.post(url, headers=headers, data=fh, timeout=600)
    except requests.RequestException as e:
        raise ApiError(f"network error during video upload: {redact_secrets(e)}",
                       network=True) from e
    if resp.status_code >= 400:
        raise _error_from_response(resp)
    try:
        data = resp.json()
    except ValueError as e:
        raise ApiError(f"video upload returned non-JSON (HTTP {resp.status_code}): "
                       f"{resp.text[:300]}", http_status=resp.status_code) from e
    if not data.get("success"):
        msg = data.get("debug_info", {}).get("message") or str(data)
        raise ApiError(f"video upload failed: {msg}", raw=data)
    return data


def get_container_status(account, container_id):
    c = Client(account["access_token"])
    return c.request("GET", graph_url(container_id),
                     params={"fields": "status_code,status"}, auth_param=True)


def publish(account, container_id):
    c = Client(account["access_token"])
    data = c.request("POST", graph_url(f"{account['ig_user_id']}/media_publish"),
                     data={"creation_id": container_id}, auth_param=True)
    return data["id"]


def recent_media(account, limit=5):
    c = Client(account["access_token"])
    return c.request("GET", graph_url(f"{account['ig_user_id']}/media"),
                     params={"fields": "id,timestamp,permalink,media_type",
                             "limit": limit}, auth_param=True)


def media_permalink(account, media_id):
    c = Client(account["access_token"])
    data = c.request("GET", graph_url(media_id),
                     params={"fields": "permalink"}, auth_param=True)
    return data.get("permalink")


# ---- token minting -------------------------------------------------------

def exchange_short_user_token(short_token):
    app_id = env("FB_APP_ID")
    app_secret = env("FB_APP_SECRET")
    r = Client().request("GET", graph_url("oauth/access_token"), params={
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": short_token,
    })
    return r["access_token"]


def page_tokens(long_user_token):
    r = Client(long_user_token).request("GET", graph_url("me/accounts"), params={
        "access_token": long_user_token,
    })
    return {p["id"]: p for p in r.get("data", [])}


# ---- commands ------------------------------------------------------------

def _fmt_expiry(expires_at):
    if expires_at in (0, None):
        return "never"
    return datetime.fromtimestamp(int(expires_at), tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def cmd_check(args):
    accounts = load_accounts()
    app_id = env("FB_APP_ID", required=False)
    app_secret = env("FB_APP_SECRET", required=False)
    app_token = f"{app_id}|{app_secret}" if app_id and app_secret else None
    ok = True
    for name in sorted(accounts):
        acct = accounts[name]
        print(f"\n=== {name} ===")
        print(f"ig_user_id : {acct.get('ig_user_id')}   page_id: {acct.get('page_id') or '-'}")
        print(f"timezone   : {acct.get('timezone')}")
        info = {}
        try:
            if app_token:
                info = debug_token(acct["access_token"], app_token).get("data", {})
                scopes = set(info.get("scopes", []))
                missing = REQUIRED_SCOPES - scopes
                print(f"token valid: {info.get('is_valid')}   expires: "
                      f"{_fmt_expiry(info.get('expires_at'))}")
                print(f"missing permissions: {sorted(missing) or 'none'}")
                if missing:
                    ok = False
            try:
                u = get_ig_user(acct)
            except ApiError:
                u = None
                for item in assigned_ig_accounts(acct):
                    if item.get("id") == acct["ig_user_id"]:
                        u = item
                        break
                if u is None:
                    raise
            print(f"instagram  : @{u.get('username')} ({u.get('id')})")
            if acct.get("page_id"):
                try:
                    page = get_page_ig(acct["page_id"], acct["access_token"])
                    linked = (page.get("instagram_business_account") or {}).get("id")
                    if linked and linked != acct["ig_user_id"]:
                        print(f"WARNING: page is linked to instagram id {linked}, "
                              f"accounts.json says {acct['ig_user_id']}")
                        ok = False
                    elif not linked:
                        print("page link : not visible to this token "
                              "(fine for a Unified Login system-user token)")
                except ApiError as e:
                    print(f"page link : skipped ({e})")
            used = quota(acct)
            print(f"quota used : {used}/100 posts (24h)")
            if info and not info.get("is_valid"):
                ok = False
        except ApiError as e:
            ok = False
            print(f"ERROR: {e}")
    if not ok:
        print("\ncheck: FAILED")
        raise SystemExit(1)
    print("\ncheck: ok")


def cmd_token(args):
    short = args.short_user_token
    try:
        long_user = exchange_short_user_token(short)
        source = "exchanged to a long-lived user token"
    except ApiError as e:
        log(f"exchange failed ({e}); trying the token as a long-lived user token")
        long_user = short
        source = "used as-is (already long-lived)"
    try:
        pages = page_tokens(long_user)
    except ApiError as e:
        die(f"/me/accounts failed: {e}")
    if not pages:
        die("no Pages returned by /me/accounts; check the token has pages_show_list")
    print("Token source:", source)
    if args.page_id:
        if args.page_id not in pages:
            die(f"Page {args.page_id} not found in /me/accounts. "
                f"Pages visible: {', '.join(pages) or '(none)'}")
        chosen = pages[args.page_id]
    elif len(pages) == 1:
        chosen = next(iter(pages.values()))
    else:
        die("Multiple Pages visible; pass --page-id. Pages: " + ", ".join(pages))
    token = chosen["access_token"]
    print("Page id   :", chosen.get("id"))
    print("Page name :", chosen.get("name"))
    print("Tasks     :", ",".join(chosen.get("tasks", [])))
    print("Token     :", token)
    if args.account:
        try:
            accts = load_accounts()
        except SystemExit:
            accts = None
        if accts is None:
            print(f"accounts.json not found at {accounts_path()}; create the account "
                  f"first (./ig add-account ...). Token printed above.")
        elif args.account in accts:
            accts[args.account]["access_token"] = token
            save_accounts(accts)
            print(f"Saved token to accounts.json for '{args.account}'.")
        else:
            print(f"Account '{args.account}' not in accounts.json; token not saved.")
    else:
        print("Pass --account NAME to save this token into accounts.json.")


def main(argv=None):
    p = argparse.ArgumentParser(description="Instagram Graph API helper")
    sub = p.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("check", help="verify token, permissions, account, quota")
    sc.set_defaults(func=cmd_check)

    st = sub.add_parser("token", help="mint a long-lived Page token from a short-lived user token")
    st.add_argument("short_user_token")
    st.add_argument("--page-id", help="Page to pick if /me/accounts returns several")
    st.add_argument("--account", help="save the minted token into this accounts.json entry")
    st.set_defaults(func=cmd_token)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
