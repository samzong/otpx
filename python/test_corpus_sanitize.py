from __future__ import annotations

import time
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
        1, "a1", uid, "dom1", f"s{uid}", role, subject,
        subject_skeleton_hash(subject), ("otp_en",) if is_otp else ("neg_billing",), is_otp,
    )


class CorpusSanitizeTests(unittest.TestCase):
    def test_sanitizer_scrubs_pii_and_preserves_structure_and_style_bytes(self) -> None:
        san = Sanitizer("salt-001", ["alice", "张三丰", "张三", "José"])
        subj = san.sanitize_text_segment("Your code is 482913 for alice@bank.com, alice_dev, josé")
        raw_html = (
            "<html><head><meta http-equiv=\"Content-Type\" content=\"text/html; charset=UTF-8\">"
            "<style><!-- .hero{font-family:'微软雅黑'} /* <alice@bank.com> */ --></style>"
            "<script>for(var i=0; i < 10; i++){}</script></head>"
            "<body><!-- 注释测试 --><img alt=\"Alice's 482913\" title=alice>"
            "<div style=\"background:url(https://bank.com/t?e=alice@bank.com);font-size:28px\">"
            "<a href=\" https://bank.com/verify?t=secret\">V</a><a href=https://bank.com/u>U</a>"
            "Hi 张三丰 and 张三 and JOSÉ, 482913</div></body></html>"
        )
        clean_html = san.sanitize_html(raw_html)
        for leaked in ("482913", "alice", "bank.com", "张三", "josé"):
            self.assertNotIn(leaked, subj.lower())
            self.assertNotIn(leaked, clean_html.lower())
        mapped = [tok for tok in subj.split() if tok.isdigit() and len(tok) == 6]
        self.assertEqual(len(mapped), 1)
        self.assertIn("user_dev", subj)
        self.assertIn('<meta http-equiv="Content-Type" content="text/html; charset=UTF-8">', clean_html)
        self.assertIn(f'<img alt="user\'s {mapped[0]}" title=user>', clean_html)
        self.assertIn("font-size:28px", clean_html)
        self.assertIn(f"Hi user and user and user, {mapped[0]}", clean_html)
        self.assertEqual(html_head_style_bytes(raw_html), html_head_style_bytes(clean_html))
        self.assertEqual(
            san.sanitize_text_segment("link https://bank.com/verify?t=secret"),
            f"link {san.sanitize_url('https://bank.com/verify?t=secret')}",
        )

    def test_domain_capped_selection_respects_caps_and_skeleton_diversity(self) -> None:
        headers = [
            _header(uid, f"Login code {uid}" if uid % 2 == 0 else f"Security code {uid}", True)
            for uid in range(1, 25)
        ] + [_header(uid, f"Invoice {uid}", False, role="billing") for uid in range(100, 130)]
        sel_otp, sel_neg, o_cap, n_cap = select_domain_capped(headers, otp_cap=10, neg_cap=15)
        self.assertEqual((len(sel_otp), len(sel_neg), o_cap, n_cap), (10, 15, 10, 15))
        self.assertEqual(len({h.subj_skeleton for h in sel_otp}), 2)

    def test_role_domain_otp_and_linear_time_skeleton(self) -> None:
        self.assertEqual(extract_domain("Security <no-reply+tag@Sub.Bank.Example.>"), "sub.bank.example")
        self.assertEqual(extract_safe_role("Security <no-reply+tag@Sub.Bank.Example.>"), "noreply")
        self.assertEqual(extract_safe_role("custom-name@example.com"), "noreply")
        self.assertTrue(subject_looks_like_otp("Your verification code is 123456"))
        self.assertFalse(subject_looks_like_otp("Monthly invoice statement"))
        t0 = time.monotonic()
        subject_skeleton_hash("a" * 50000)
        Sanitizer("salt-001").sanitize_text_segment("A" * 50000)
        self.assertLess(time.monotonic() - t0, 0.5)


if __name__ == "__main__":
    unittest.main()
