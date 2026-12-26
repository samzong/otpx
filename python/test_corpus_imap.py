from __future__ import annotations

import base64
import unittest

from corpus_imap import (
    AccountCreds,
    SEXPR_TOK_RE,
    TextPartInfo,
    collect_text_parts,
    decode_body,
    find_all_mailbox,
    open_readonly_imap,
    parse_headers,
    parse_sexpr,
)


class _FakeIMAP:
    def __init__(self, host: str, port: int) -> None:
        self.host = host
        self.port = port
        self.calls: list[tuple[object, ...]] = []

    def authenticate(self, mech: str, cb) -> tuple[str, list[bytes]]:
        self.calls.append(("authenticate", mech, cb(b""), cb(b"error-challenge")))
        return "OK", [b"Success"]

    def list(self) -> tuple[str, list[bytes]]:
        return "OK", [
            b'(\\HasNoChildren \\Noselect) "/" "[Gmail]"',
            b'(\\All \\HasNoChildren) "/" "[Gmail]/All Mail"',
        ]

    def select(self, mailbox: str, readonly: bool = False) -> tuple[str, list[bytes]]:
        self.calls.append(("select", mailbox, readonly))
        return "OK", [b"42"]

    def logout(self) -> tuple[str, list[bytes]]:
        self.calls.append(("logout",))
        return "BYE", []


class CorpusImapTests(unittest.TestCase):
    def test_parse_headers_unfolds_and_decodes_rfc2047(self) -> None:
        raw = (
            b"Subject: =?UTF-8?B?5oKo55qE6aqM6K+B56CB?=\r\n"
            b" 482913\r\n"
            b"From: =?UTF-8?Q?Security_Team?= <no-reply@bank.example>\r\n\r\n"
        )
        subj, sender = parse_headers(raw)
        self.assertEqual(subj, "您的验证码 482913")
        self.assertEqual(sender, "Security Team <no-reply@bank.example>")
        _, bad_from = parse_headers(b"From: =?utf-8?q?a=0a?=\r\n\r\n")
        self.assertEqual(bad_from, "a")

    def test_parse_sexpr_and_collect_text_parts_ignores_multipart_params(self) -> None:
        bs = (
            '(("TEXT" "PLAIN" ("CHARSET" "UTF-8") NIL NIL "QUOTED-PRINTABLE" 120 4)'
            '("TEXT" "HTML" ("CHARSET" "UTF-8") NIL NIL "BASE64" 512 8)'
            ' "ALTERNATIVE" ("BOUNDARY" "abc"))'
        )
        tree, _ = parse_sexpr(SEXPR_TOK_RE.findall(bs))
        parts: list[TextPartInfo] = []
        collect_text_parts(tree, [], parts)
        self.assertEqual(
            parts,
            [
                TextPartInfo("1", "PLAIN", "UTF-8", "QUOTED-PRINTABLE", 120),
                TextPartInfo("2", "HTML", "UTF-8", "BASE64", 512),
            ],
        )

    def test_decode_body_handles_base64_quopri_and_unknown_charset(self) -> None:
        encoded = base64.b64encode("Code 482913".encode("utf-8"))
        self.assertEqual(decode_body(encoded, "BASE64", "UTF-8"), ("Code 482913", True))
        self.assertEqual(decode_body(b"Code=20482913", "QUOTED-PRINTABLE", "UTF-8"), ("Code 482913", True))
        text, ok = decode_body(b"Code 482913", "7BIT", "x-nonexistent-charset")
        self.assertEqual((text, ok), ("Code 482913", False))
        gb_trunc = "您的验证码是 482913，请勿泄露".encode("gb18030")[:-1]
        gb_text, gb_ok = decode_body(gb_trunc, "8BIT", "gb18030")
        self.assertFalse(gb_ok)
        self.assertIn("您的验证码是 482913", gb_text)

    def test_open_readonly_imap_selects_all_mail_readonly(self) -> None:
        cred = AccountCreds(1, "a1", "user@example.com", "imap.gmail.com", 993, "pw-secret", "tok123")
        self.assertNotIn("pw-secret", repr(cred))
        self.assertNotIn("tok123", repr(cred))
        imap, mailbox, exists = open_readonly_imap(cred, imap_cls=_FakeIMAP)
        self.assertEqual(find_all_mailbox([b'(\\HasNoChildren) "/" "INBOX"']), "INBOX")
        self.assertEqual(find_all_mailbox([(b'(\\All) "/" {16}', b"[Gmail]/All Mail")]), "[Gmail]/All Mail")
        self.assertEqual((mailbox, exists), ("[Gmail]/All Mail", 42))
        self.assertIn(("select", '"[Gmail]/All Mail"', True), imap.calls)
        self.assertEqual(imap.calls[0][3], b"")

        events: list[str] = []

        class _BrokenIMAP(_FakeIMAP):
            def select(self, mailbox: str, readonly: bool = False):
                raise OSError("EOF")

            def logout(self):
                events.append("logout")
                raise OSError("broken pipe")

            def shutdown(self):
                events.append("shutdown")

        with self.assertRaises(OSError):
            open_readonly_imap(cred, imap_cls=_BrokenIMAP)
        self.assertEqual(events, ["logout", "shutdown"])


if __name__ == "__main__":
    unittest.main()
