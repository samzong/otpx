from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from corpus_collect import (
    collect_account_records,
    ensure_output_writable,
    fetch_headers,
    search_uids,
    write_jsonl_atomic,
)
from corpus_imap import AccountCreds


class _FakeCollectorIMAP:
    capabilities = ("IMAP4REV1", "X-GM-EXT-1")

    def __init__(self) -> None:
        self.literal: bytes | None = None
        self.commands: list[tuple[object, ...]] = []

    def uid(self, cmd: str, *args: object) -> tuple[str, list[object]]:
        self.commands.append(("UID", cmd, args, self.literal))
        self.literal = None
        if cmd == "SEARCH":
            return "OK", [b"101"]
        if cmd == "FETCH" and "HEADER.FIELDS" in str(args[1]):
            hdr = b"From: Security <no-reply@bank.example>\r\nSubject: Your code is 482913\r\n\r\n"
            return "OK", [(b"1 (UID 101 BODY[HEADER.FIELDS (FROM SUBJECT)] {72}", hdr)]
        if cmd == "FETCH" and "BODYSTRUCTURE" in str(args[1]):
            bs = (
                b'1 (UID 101 BODYSTRUCTURE (("TEXT" "PLAIN" ("CHARSET" "UTF-8") NIL NIL "7BIT" 36 1)'
                b'("TEXT" "HTML" ("CHARSET" "UTF-8") NIL NIL "7BIT" 65 1) "ALTERNATIVE"))'
            )
            return "OK", [bs]
        if cmd == "FETCH" and "BODY.PEEK[1]" in str(args[1]):
            plain = b"Hi alice, your code is 482913."
            html = b"<html><body><p>Hi alice, code 482913</p></body></html>"
            return "OK", [
                (b"1 (UID 101 BODY[1]<0> {30}", plain),
                (b"BODY[2]<0> {54}", html),
            ]
        return "NO", []

    def fetch(self, seq_spec: str, query: str) -> tuple[str, list[object]]:
        self.commands.append(("FETCH", seq_spec, query))
        return "OK", [b"1 (UID 101)"]


class CorpusCollectTests(unittest.TestCase):
    def test_output_guard_and_atomic_write_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "sanitized_corpus.jsonl"
            out.write_text("existing\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                ensure_output_writable(out, overwrite=False)
            ensure_output_writable(out, overwrite=True)
            self.assertEqual(os.stat(tmp).st_mode & 0o777, 0o700)
            written = write_jsonl_atomic(out, [{"id": "a1_101", "subject": "Code"}])
            self.assertEqual(written, 1)
            self.assertEqual(os.stat(out).st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["id"], "a1_101")

    def test_readonly_collection_uses_body_peek_and_scrubs_pii(self) -> None:
        imap = _FakeCollectorIMAP()
        cred = AccountCreds(1, "a1", "alice@example.com", "imap.gmail.com", 993, None, "tok")
        uid_tags = search_uids(imap, exists=1, bg_target=1)
        self.assertIn(101, uid_tags)
        metas = fetch_headers(imap, cred, uid_tags)
        self.assertEqual(len(metas), 1)
        records = collect_account_records(imap, metas, ["alice"], max_part_bytes=65536)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertNotIn("482913", str(rec["subject"]))
        self.assertNotIn("482913", str(rec["plain"]))
        self.assertNotIn("alice", str(rec["plain"]).lower())
        self.assertNotIn("alice", str(rec["html"]).lower())
        self.assertTrue(rec["has_plain"] and rec["has_html"])
        fetches = [str(c[2][1]) for c in imap.commands if c[0] == "UID" and c[1] == "FETCH"]
        self.assertTrue(any("BODY.PEEK[1]<0.65536>" in f for f in fetches))
        self.assertFalse(any("STORE" in str(c) for c in imap.commands))


if __name__ == "__main__":
    unittest.main()
