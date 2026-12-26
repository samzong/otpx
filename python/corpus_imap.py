from __future__ import annotations

import base64
import email
import email.header
import email.policy
import imaplib
import json
import os
import plistlib
import quopri
import re
import subprocess
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APPLE_REF_EPOCH = 978307200.0
SEXPR_TOK_RE = re.compile(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+')
LIST_LINE_RE = re.compile(r'^\(([^)]*)\)\s+(?:"(?:\\.|[^"\\])*"|NIL)\s+(.+)$', re.IGNORECASE)


@dataclass(frozen=True)
class AccountCreds:
    acct_idx: int
    acct_tag: str
    email: str
    host: str
    port: int
    password: str | None = field(repr=False)
    access_token: str | None = field(repr=False)


@dataclass(frozen=True)
class TextPartInfo:
    section: str
    subtype: str
    charset: str
    encoding: str
    octets: int


def _decode_header_fallback(raw: str) -> str:
    parts: list[str] = []
    for chunk, charset in email.header.decode_header(raw):
        if isinstance(chunk, bytes):
            try:
                parts.append(chunk.decode(charset or "utf-8", errors="replace"))
            except LookupError:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(chunk)
    return "".join(parts)


def parse_headers(raw_bytes: bytes) -> tuple[str, str]:
    msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
    values: list[str] = []
    for field_name in ("Subject", "From"):
        try:
            val = msg.get(field_name)
            values.append("" if val is None else str(val).strip())
        except Exception:
            raw_msg = email.message_from_bytes(raw_bytes)
            values.append(_decode_header_fallback(str(raw_msg.get(field_name, ""))).strip())
    return values[0], values[1]


def parse_sexpr(tokens: list[str], pos: int = 0) -> tuple[object, int]:
    if pos >= len(tokens):
        return None, pos
    tok = tokens[pos]
    if tok == "(":
        items: list[object] = []
        pos += 1
        while pos < len(tokens) and tokens[pos] != ")":
            val, pos = parse_sexpr(tokens, pos)
            items.append(val)
        return items, pos + 1
    if tok.startswith('"') and tok.endswith('"'):
        return re.sub(r"\\(.)", r"\1", tok[1:-1]), pos + 1
    return None if tok.upper() == "NIL" else tok, pos + 1


def collect_text_parts(node: object, path: list[int], out: list[TextPartInfo]) -> None:
    if not isinstance(node, list) or not node:
        return
    if isinstance(node[0], list):
        part_idx = 0
        for child in node:
            if isinstance(child, list):
                part_idx += 1
                collect_text_parts(child, path + [part_idx], out)
            else:
                break
        return
    media = node[0].upper() if isinstance(node[0], str) else ""
    subtype = node[1].upper() if len(node) > 1 and isinstance(node[1], str) else ""
    if media == "TEXT" and subtype in ("PLAIN", "HTML"):
        charset = "UTF-8"
        if len(node) > 2 and isinstance(node[2], list):
            params = node[2]
            for i in range(0, len(params) - 1, 2):
                if isinstance(params[i], str) and params[i].upper() == "CHARSET" and isinstance(params[i + 1], str):
                    charset = params[i + 1].upper()
        encoding = node[5].upper() if len(node) > 5 and isinstance(node[5], str) else "7BIT"
        octets = int(node[6]) if len(node) > 6 and isinstance(node[6], str) and node[6].isdigit() else 0
        section = ".".join(str(x) for x in path) if path else "1"
        out.append(TextPartInfo(section, subtype, charset, encoding, octets))


def decode_body(raw: bytes, encoding: str, charset: str) -> tuple[str, bool]:
    enc = encoding.upper()
    ok = True
    try:
        if enc == "BASE64":
            cleaned = re.sub(rb"[^A-Za-z0-9+/=]", b"", raw)
            cleaned = cleaned[: len(cleaned) - (len(cleaned) % 4)]
            data = base64.b64decode(cleaned)
        elif enc == "QUOTED-PRINTABLE":
            data = quopri.decodestring(raw)
        else:
            data = raw
    except Exception:
        data = raw
        ok = False
    codec = charset or "utf-8"
    try:
        text = data.decode(codec, errors="strict")
    except UnicodeDecodeError:
        text = data.decode(codec, errors="replace")
        ok = False
    except (LookupError, ValueError):
        text = data.decode("utf-8", errors="replace")
        ok = False
    return text, ok


def load_mailbell_accounts(filter_accounts: set[str]) -> list[AccountCreds]:
    prefs_path = Path.home() / "Library/Preferences/com.samzong.mailbell.plist"
    app_plist_path = Path("/Applications/Mailbell.app/Contents/Info.plist")
    if not prefs_path.exists():
        raise FileNotFoundError(f"Mailbell preferences not found: {prefs_path}")
    prefs = plistlib.loads(prefs_path.read_bytes())
    raw_accounts = prefs.get("mailbell.accounts")
    acc_list = json.loads(raw_accounts.decode("utf-8")) if isinstance(raw_accounts, bytes) else (raw_accounts or [])
    client_id = os.environ.get("MAILBELL_GOOGLE_CLIENT_ID", "")
    client_secret = os.environ.get("MAILBELL_GOOGLE_CLIENT_SECRET", "")
    if not client_id and app_plist_path.exists():
        app_plist = plistlib.loads(app_plist_path.read_bytes())
        client_id = str(app_plist.get("MailbellGoogleClientID") or "")
        client_secret = str(app_plist.get("MailbellGoogleClientSecret") or "")
    if not client_id:
        raise RuntimeError("Missing Mailbell Google OAuth client ID")
    normalized_filter = {addr.lower() for addr in filter_accounts}
    creds: list[AccountCreds] = []
    for entry in acc_list:
        email_addr = str(entry.get("email") or "")
        account_id = str(entry.get("id") or "")
        if not email_addr or not account_id:
            continue
        if normalized_filter and email_addr.lower() not in normalized_filter:
            continue
        kc_account = f"mailbell.account.{account_id}.gmail.session"
        raw_secret = subprocess.check_output(
            ["/usr/bin/security", "find-generic-password", "-s", "com.samzong.mailbell", "-a", kc_account, "-w"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        tok = json.loads(raw_secret)
        access = str(tok.get("accessToken") or "")
        exp = tok.get("expiresAt")
        if not access or not isinstance(exp, (int, float)) or (exp + APPLE_REF_EPOCH) <= time.time() + 120:
            refresh = str(tok.get("refreshToken") or "")
            if not refresh:
                raise RuntimeError(f"Missing refresh token for account #{len(creds) + 1}")
            payload = {"client_id": client_id, "refresh_token": refresh, "grant_type": "refresh_token"}
            if client_secret:
                payload["client_secret"] = client_secret
            req = urllib.request.Request(
                "https://oauth2.googleapis.com/token",
                data=urllib.parse.urlencode(payload).encode("utf-8"),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                access = str(json.loads(resp.read().decode("utf-8")).get("access_token") or "")
            if not access:
                raise RuntimeError(f"Empty OAuth access token for account #{len(creds) + 1}")
        idx = len(creds) + 1
        creds.append(AccountCreds(idx, f"a{idx}", email_addr, "imap.gmail.com", 993, None, access))
    return creds


def find_all_mailbox(boxes: list[Any] | None) -> str:
    if not boxes:
        return "INBOX"
    for row in boxes:
        if isinstance(row, tuple) and len(row) >= 2:
            head = row[0].decode("utf-8", errors="replace") if isinstance(row[0], bytes) else str(row[0])
            literal = row[1].decode("utf-8", errors="replace") if isinstance(row[1], bytes) else str(row[1])
            match = LIST_LINE_RE.match(head.strip())
            if not match:
                continue
            flags = {flag.lower() for flag in match.group(1).split()}
            if "\\all" in flags and "\\noselect" not in flags:
                return literal
            continue
        text = row.decode("utf-8", errors="replace") if isinstance(row, bytes) else str(row)
        match = LIST_LINE_RE.match(text.strip())
        if not match:
            continue
        flags = {flag.lower() for flag in match.group(1).split()}
        if "\\all" in flags and "\\noselect" not in flags:
            name = match.group(2).strip()
            if name.startswith('"') and name.endswith('"'):
                return re.sub(r"\\(.)", r"\1", name[1:-1])
            return name
    return "INBOX"


def open_readonly_imap(cred: AccountCreds, imap_cls: Any = imaplib.IMAP4_SSL) -> tuple[Any, str, int]:
    imap = imap_cls(cred.host, cred.port)
    try:
        if cred.access_token:
            auth = f"user={cred.email}\x01auth=Bearer {cred.access_token}\x01\x01".encode("utf-8")
            imap.authenticate("XOAUTH2", lambda challenge: b"" if challenge else auth)
        elif cred.password:
            imap.login(cred.email, cred.password)
        else:
            raise RuntimeError("Missing IMAP password or access token")
        typ, boxes = imap.list()
        mailbox = find_all_mailbox(boxes if typ == "OK" else None)
        escaped = mailbox.replace("\\", "\\\\").replace('"', '\\"')
        target = f'"{escaped}"' if (" " in mailbox or '"' in mailbox or "\\" in mailbox) else mailbox
        typ, data = imap.select(target, readonly=True)
        if typ != "OK":
            raise RuntimeError(f"Read-only EXAMINE failed for mailbox {mailbox}")
        raw_exists = data[0].decode("ascii", "ignore") if data and isinstance(data[0], bytes) else str(data[0] if data else "")
        exists = int(raw_exists) if raw_exists.isdigit() else 0
        return imap, mailbox, exists
    except Exception:
        try:
            imap.logout()
        except Exception:
            if hasattr(imap, "shutdown"):
                try:
                    imap.shutdown()
                except Exception:
                    pass
        raise
