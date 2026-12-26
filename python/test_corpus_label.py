from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from corpus_label import label_record, resolve_dylib, run_eval, run_label, visible_text


class CorpusLabelTests(unittest.TestCase):
    def test_label_record_classifies_pos_neg_and_ambig(self) -> None:
        pos = label_record({
            "id": "a1_1", "group": "dom1", "tags": ["otp_en"],
            "subject": "Your verification code is 482913", "from": "noreply@d-dom1.example",
            "plain": "Enter verification code 482913 to sign in.", "html": "",
        })
        self.assertIsNotNone(pos)
        self.assertEqual((pos["split_label"], pos["gold_code"], pos["code_kind"]), ("pos", "482913", "d6"))
        neg = label_record({
            "id": "a1_2", "group": "dom2", "tags": ["neg_billing"],
            "subject": "Invoice 987654 ready", "from": "billing@d-dom2.example",
            "plain": "Your invoice total is $42.00.", "html": "",
        })
        self.assertIsNotNone(neg)
        self.assertEqual((neg["split_label"], neg["gold_code"]), ("neg", None))
        ambig = label_record({
            "id": "a1_3", "group": "dom3", "tags": ["otp_en"],
            "subject": "Your verification code", "from": "noreply@d-dom3.example",
            "plain": "Click the link to verify.", "html": "",
        })
        self.assertIsNone(ambig)
        t0 = time.monotonic()
        self.assertIn("!", visible_text("-" * 5000 + "!", False))
        self.assertIn("!", visible_text("On " + " " * 5000 + "!", False))
        self.assertLess(time.monotonic() - t0, 0.2)

    def test_run_label_guard_and_eval_with_compiled_dylib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw.jsonl"
            labeled = Path(tmp) / "labeled.jsonl"
            rows = [
                {"id": "a1_1", "group": "dom1", "tags": ["otp_en"], "subject": "Verification code 482913", "from": "noreply@d-dom1.example", "plain": "Your verification code is 482913.", "html": ""},
                {"id": "a1_2", "group": "dom2", "tags": ["neg_billing"], "subject": "Invoice 987654", "from": "billing@d-dom2.example", "plain": "Invoice total $42.00.", "html": ""},
            ]
            raw.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            summary = run_label(raw, labeled, overwrite=False)
            self.assertEqual((summary["pos"], summary["neg"], summary["ambig"]), (1, 1, 0))
            self.assertEqual(os.stat(labeled).st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                run_label(raw, labeled, overwrite=False)
            try:
                dylib = resolve_dylib("auto")
            except FileNotFoundError:
                self.skipTest("libotpx_core release dylib not built")
            model = Path(__file__).resolve().parents[1] / "artifacts" / "otpx.bin"
            metrics = run_eval(labeled, str(dylib), model)
            self.assertEqual((metrics["pos_docs"], metrics["neg_docs"], metrics["tp"], metrics["fp_wrong"], metrics["fp_neg"]), (1, 1, 1, 0, 0))


if __name__ == "__main__":
    unittest.main()
