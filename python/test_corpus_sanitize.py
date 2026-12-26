from __future__ import annotations

import unittest

from corpus_sanitize import (
    HeaderMeta,
    Sanitizer,
    extract_domain,
    extract_safe_role,
    html_head_style_bytes,
    select_domain_capped,
    subject_looks_like_otp,
    subject_skeleton_hash,
)


def _header(uid: int, subject: str, is_otp: bool, role: str = "noreply") -> HeaderMeta:
    return HeaderMeta(
        acct_idx=1,
        acct_tag="a1",
        uid=uid,
        group_hash="dom1",
        msg_salt=f"s{uid}",
        safe_role=role,
        subject_raw=subject,
        subj_skeleton=subject_skeleton_hash(subject),
        tags=("otp_en",) if is_otp else ("neg_billing",),
        is_suspect_otp=is_otp,
    )


class CorpusSanitizeTests(unittest.TestCase):
    def test_sanitizer_scrubs_pii_and_preserves_code_consistency_and_style_bytes(self) -> None:
        san = Sanitizer("salt-001", ["alice"])
        subj = san.sanitize_text_segment("Your code is 482913 for alice@bank.com")
        raw_html = (
            "<html><head><style>.hero{font-size:28px;color:#112233}</style></head>"
            "<body><p>Hi Alice, use 482913 at "
            "<a href=\"https://bank.com/verify?t=secret\">Verify</a></p></body></html>"
        )
        clean_html = san.sanitize_html(raw_html)
        self.assertNotIn("482913", subj)
        self.assertNotIn("482913", clean_html)
        self.assertNotIn("alice", subj.lower())
        self.assertNotIn("alice", clean_html.lower())
        self.assertNotIn("bank.com", subj.lower())
        self.assertNotIn("bank.com", clean_html.lower())
        self.assertIn(".example/p/", clean_html)
        mapped = [tok for tok in subj.split() if tok.isdigit() and len(tok) == 6]
        self.assertEqual(len(mapped), 1)
        self.assertIn(mapped[0], clean_html)
        self.assertEqual(html_head_style_bytes(raw_html), html_head_style_bytes(clean_html))

    def test_domain_capped_selection_respects_caps_and_skeleton_diversity(self) -> None:
        headers = [
            _header(uid, f"Login code {uid}" if uid % 2 == 0 else f"Security code {uid}", True)
            for uid in range(1, 25)
        ] + [
            _header(uid, f"Invoice {uid}", False, role="billing")
            for uid in range(100, 130)
        ]
        sel_otp, sel_neg, o_cap, n_cap = select_domain_capped(headers, otp_cap=10, neg_cap=15)
        self.assertEqual((len(sel_otp), len(sel_neg), o_cap, n_cap), (10, 15, 10, 15))
        self.assertEqual(len({h.subj_skeleton for h in sel_otp}), 2)

    def test_role_domain_and_otp_subject_detection(self) -> None:
        self.assertEqual(extract_domain("Security <no-reply+tag@Sub.Bank.Example.>"), "sub.bank.example")
        self.assertEqual(extract_safe_role("Security <no-reply+tag@Sub.Bank.Example.>"), "noreply")
        self.assertEqual(extract_safe_role("custom-name@example.com"), "noreply")
        self.assertTrue(subject_looks_like_otp("Your verification code is 123456"))
        self.assertFalse(subject_looks_like_otp("Monthly invoice statement"))


if __name__ == "__main__":
    unittest.main()
