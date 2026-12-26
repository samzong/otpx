from __future__ import annotations

import ctypes
import json
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix

from bloom_words import BLOOM_K

NUM_DENSE = 56
NUM_CHANNELS = 6
HEADER_SIZE = 64
MLP_HIDDEN = 12
MODEL_VERSION = 2
MODEL_KIND_LINEAR = 0
MODEL_KIND_MLP12 = 1
MODEL_KIND_GBDT = 2
MAX_HASHES_PER_CAND = 4096
MAX_INTENT_HASHES = 4096


class OtpxFFI:
    def __init__(self, dylib_path: str) -> None:
        lib = ctypes.CDLL(dylib_path)
        self.lib = lib
        lib.otpx_workspace_size.restype = ctypes.c_size_t
        lib.otpx_workspace_init.argtypes = [ctypes.c_void_p]
        lib.otpx_prepare.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint16,
            ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_char_p, ctypes.c_size_t,
            ctypes.c_uint8, ctypes.c_uint8,
        ]
        lib.otpx_prepare.restype = ctypes.c_int32
        lib.otpx_get_candidate.argtypes = [
            ctypes.c_void_p, ctypes.c_size_t,
            ctypes.c_char_p, ctypes.POINTER(ctypes.c_float),
        ]
        lib.otpx_get_candidate.restype = ctypes.c_int32
        lib.otpx_get_mail_intent_hashes.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_int8),
            ctypes.c_size_t,
        ]
        lib.otpx_get_mail_intent_hashes.restype = ctypes.c_int32
        lib.otpx_get_candidate_hashes.argtypes = [
            ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.POINTER(ctypes.c_uint32),
            ctypes.POINTER(ctypes.c_int8),
            ctypes.c_size_t,
        ]
        lib.otpx_get_candidate_hashes.restype = ctypes.c_int32

        ws_size = lib.otpx_workspace_size()
        self.ws_buf = ctypes.create_string_buffer(ws_size)
        lib.otpx_workspace_init(self.ws_buf)

        self.code_buf = ctypes.create_string_buffer(16)
        self.dense_buf = (ctypes.c_float * NUM_DENSE)()
        self.ch_buf = (ctypes.c_uint8 * MAX_HASHES_PER_CAND)()
        self.bk_buf = (ctypes.c_uint32 * MAX_HASHES_PER_CAND)()
        self.sg_buf = (ctypes.c_int8 * MAX_HASHES_PER_CAND)()
        self.ibk_buf = (ctypes.c_uint32 * MAX_INTENT_HASHES)()
        self.isg_buf = (ctypes.c_int8 * MAX_INTENT_HASHES)()

    def featurize(
        self,
        subject: str,
        sender: str,
        body: str,
        is_html: bool,
        is_complete: bool,
        bloom: bytes,
        hash_buckets: int,
    ):
        sb = subject.encode("utf-8", errors="ignore")
        fb = sender.encode("utf-8", errors="ignore")
        bb = body.encode("utf-8", errors="ignore")
        k = self.lib.otpx_prepare(
            self.ws_buf,
            bloom, len(bloom), BLOOM_K,
            sb, len(sb),
            fb, len(fb),
            bb, len(bb),
            1 if is_html else 0,
            1 if is_complete else 0,
        )
        nih = self.lib.otpx_get_mail_intent_hashes(
            self.ws_buf, hash_buckets, self.ibk_buf, self.isg_buf, MAX_INTENT_HASHES,
        )
        ni = min(max(0, nih), MAX_INTENT_HASHES)
        intent_b = np.ctypeslib.as_array(self.ibk_buf)[:ni].copy()
        intent_s = np.ctypeslib.as_array(self.isg_buf)[:ni].copy()

        out = []
        for i in range(max(0, k)):
            clen = self.lib.otpx_get_candidate(self.ws_buf, i, self.code_buf, self.dense_buf)
            if clen <= 0:
                continue
            code = self.code_buf.raw[:clen].decode("ascii", errors="ignore")
            dense = np.ctypeslib.as_array(self.dense_buf).copy()
            nh = self.lib.otpx_get_candidate_hashes(
                self.ws_buf, i, hash_buckets,
                self.ch_buf, self.bk_buf, self.sg_buf, MAX_HASHES_PER_CAND,
            )
            n = min(max(0, nh), MAX_HASHES_PER_CAND)
            ch_arr = np.ctypeslib.as_array(self.ch_buf)[:n].copy()
            bk_arr = np.ctypeslib.as_array(self.bk_buf)[:n].copy()
            sg_arr = np.ctypeslib.as_array(self.sg_buf)[:n].copy()
            out.append((code, dense, (ch_arr, bk_arr, sg_arr)))
        return (intent_b, intent_s), out


def norm_denom(count: int) -> float:
    return 1.0 if count <= 1 else math.sqrt(float(count))


@dataclass
class DocStore:
    n_docs: int
    n_cands: int
    hash_buckets: int
    doc_ids: list[str]
    groups: list[str]
    group_ids: np.ndarray
    families: list[str]
    is_pos_doc: np.ndarray
    gold_codes: list[str | None]
    is_real: np.ndarray
    is_otpbench: np.ndarray
    cand_offsets: np.ndarray
    cand_codes: list[str]
    cand_y: np.ndarray
    cand_doc: np.ndarray
    struct_X: np.ndarray
    X_intent: csr_matrix
    X_ch: list[csr_matrix]
    X_local: csr_matrix


def build_doc_store(
    ffi: OtpxFFI,
    raw_items: list[dict],
    bloom: bytes,
    hash_buckets: int,
    label: str = "dataset",
) -> DocStore:
    t0 = time.time()
    n_docs = len(raw_items)
    doc_ids: list[str] = []
    groups: list[str] = []
    families: list[str] = []
    is_pos_doc = np.zeros(n_docs, dtype=bool)
    gold_codes: list[str | None] = []
    is_real = np.zeros(n_docs, dtype=bool)
    is_otpbench = np.zeros(n_docs, dtype=bool)
    cand_offsets = np.zeros(n_docs + 1, dtype=np.int32)

    cand_codes: list[str] = []
    cand_y_list: list[int] = []
    cand_doc_list: list[int] = []
    struct_list: list[np.ndarray] = []

    int_indptr = [0]
    int_idx_parts: list[np.ndarray] = []
    int_val_parts: list[np.ndarray] = []

    ch_indptr = [[0] for _ in range(NUM_CHANNELS)]
    ch_idx_parts: list[list[np.ndarray]] = [[] for _ in range(NUM_CHANNELS)]
    ch_val_parts: list[list[np.ndarray]] = [[] for _ in range(NUM_CHANNELS)]

    oracle_miss = 0
    pos_total = 0

    for di, it in enumerate(raw_items):
        gold = it.get("gold_code")
        is_pos = gold is not None
        doc_ids.append(it["id"])
        groups.append(it["group"])
        families.append(it["family"])
        is_pos_doc[di] = is_pos
        gold_codes.append(gold)
        is_real[di] = bool(it.get("is_real", False))
        is_otpbench[di] = bool(it.get("is_otpbench", False))

        (ib, isg), cands_raw = ffi.featurize(
            it["subject"], it["sender"], it["body"],
            bool(it["is_html"]), bool(it["is_complete"]),
            bloom, hash_buckets,
        )
        if len(ib) > 0:
            inv = np.float32(1.0 / norm_denom(len(ib)))
            order = np.argsort(ib)
            sb = ib[order]
            sv = isg[order].astype(np.float32) * inv
            uniq_b, idx_start = np.unique(sb, return_index=True)
            sum_v = np.add.reduceat(sv, idx_start)
            nz = sum_v != 0.0
            uniq_b = uniq_b[nz].astype(np.int32)
            sum_v = sum_v[nz]
            int_idx_parts.append(uniq_b)
            int_val_parts.append(sum_v)
            int_indptr.append(int_indptr[-1] + len(uniq_b))
        else:
            int_indptr.append(int_indptr[-1])

        found_gold = False
        for code, dense, (chs, bks, sgs) in cands_raw:
            y = 1 if (is_pos and code == gold) else 0
            if y == 1:
                found_gold = True
            cand_codes.append(code)
            cand_y_list.append(y)
            cand_doc_list.append(di)
            struct_list.append(dense)

            for ch in (0, 2, 3, 4, 5):
                m = chs == ch
                if np.any(m):
                    cb = bks[m]
                    cs = sgs[m]
                    inv_c = np.float32(1.0 / norm_denom(len(cb)))
                    order = np.argsort(cb)
                    sb = cb[order]
                    sv = cs[order].astype(np.float32) * inv_c
                    uniq_b, idx_start = np.unique(sb, return_index=True)
                    sum_v = np.add.reduceat(sv, idx_start)
                    nz = sum_v != 0.0
                    uniq_b = uniq_b[nz].astype(np.int32)
                    sum_v = sum_v[nz]
                    ch_idx_parts[ch].append(uniq_b)
                    ch_val_parts[ch].append(sum_v)
                    ch_indptr[ch].append(ch_indptr[ch][-1] + len(uniq_b))
                else:
                    ch_indptr[ch].append(ch_indptr[ch][-1])
            ch_indptr[1].append(0)

        cand_offsets[di + 1] = len(cand_codes)
        if is_pos:
            pos_total += 1
            if not found_gold:
                oracle_miss += 1

    n_cands = len(cand_codes)
    uniq_groups = sorted(set(groups))
    g2id = {g: i for i, g in enumerate(uniq_groups)}
    group_ids = np.array([g2id[g] for g in groups], dtype=np.int32)

    X_intent = csr_matrix(
        (
            np.concatenate(int_val_parts) if int_val_parts else np.empty(0, dtype=np.float32),
            np.concatenate(int_idx_parts) if int_idx_parts else np.empty(0, dtype=np.int32),
            np.array(int_indptr, dtype=np.int32),
        ),
        shape=(n_docs, hash_buckets),
        dtype=np.float32,
    )

    X_ch: list[csr_matrix] = []
    for ch in range(NUM_CHANNELS):
        if ch == 1:
            X_ch.append(csr_matrix((n_cands, hash_buckets), dtype=np.float32))
        else:
            X_ch.append(
                csr_matrix(
                    (
                        np.concatenate(ch_val_parts[ch]) if ch_val_parts[ch] else np.empty(0, dtype=np.float32),
                        np.concatenate(ch_idx_parts[ch]) if ch_idx_parts[ch] else np.empty(0, dtype=np.int32),
                        np.array(ch_indptr[ch], dtype=np.int32),
                    ),
                    shape=(n_cands, hash_buckets),
                    dtype=np.float32,
                )
            )
    X_local = (X_ch[0] + X_ch[2] + X_ch[3] + X_ch[4] + X_ch[5]).tocsr()

    struct_X = np.vstack(struct_list).astype(np.float32) if struct_list else np.zeros((0, NUM_DENSE), dtype=np.float32)
    cand_y = np.array(cand_y_list, dtype=np.int32)
    cand_doc = np.array(cand_doc_list, dtype=np.int32)

    dt = time.time() - t0
    if pos_total > 0:
        print(
            f"[{label}] docs={n_docs} cands={n_cands} oracle_rec={pos_total - oracle_miss}/{pos_total} "
            f"({(pos_total - oracle_miss)/pos_total:.4f}) built in {dt:.1f}s",
            flush=True,
        )
    return DocStore(
        n_docs=n_docs,
        n_cands=n_cands,
        hash_buckets=hash_buckets,
        doc_ids=doc_ids,
        groups=groups,
        group_ids=group_ids,
        families=families,
        is_pos_doc=is_pos_doc,
        gold_codes=gold_codes,
        is_real=is_real,
        is_otpbench=is_otpbench,
        cand_offsets=cand_offsets,
        cand_codes=cand_codes,
        cand_y=cand_y,
        cand_doc=cand_doc,
        struct_X=struct_X,
        X_intent=X_intent,
        X_ch=X_ch,
        X_local=X_local,
    )


def cand_indices_for_docs(store: DocStore, doc_indices: np.ndarray) -> np.ndarray:
    mask = np.zeros(store.n_docs, dtype=bool)
    mask[doc_indices] = True
    return np.flatnonzero(mask[store.cand_doc])



def load_real_labeled(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8", newline="\n") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("split_label") in ("pos", "neg"):
                rows.append({
                    "id": r["id"],
                    "group": f"real_{r['group']}",
                    "family": r.get("family", "real"),
                    "subject": r.get("subject", ""),
                    "sender": r.get("from", ""),
                    "body": r.get("body", ""),
                    "is_html": bool(r.get("is_html", False)),
                    "is_complete": bool(r.get("is_complete", True)),
                    "gold_code": r.get("gold_code") if r.get("split_label") == "pos" else None,
                    "is_real": True,
                })
    return rows


def load_otpbench_train(path: Path) -> list[dict]:
    if not str(path) or not path.exists():
        return []
    if path.name != "train.jsonl":
        raise ValueError(f"Only train.jsonl is permitted for --otpbench-train, got {path.name}")
    rows = []
    with path.open("r", encoding="utf-8", newline="\n") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            is_pos = r.get("label") == "positive"
            raw_gold = r.get("gold_code")
            norm_gold = raw_gold.replace("-", "").replace(" ", "") if (is_pos and isinstance(raw_gold, str)) else None
            rows.append({
                "id": f"ob_{r['id']}",
                "group": f"otpbench_{r['source_project']}",
                "family": f"otpbench_{r.get('trap_category') or ('pos_' + str(r.get('code_kind')))}",
                "subject": r.get("subject", ""),
                "sender": r.get("from", ""),
                "body": r.get("body", ""),
                "is_html": bool(r.get("is_html", False)),
                "is_complete": True,
                "gold_code": norm_gold,
                "is_real": False,
                "is_otpbench": True,
            })
    return rows


def resolve_default_dylib(hint: str = "auto") -> str:
    if hint and hint != "auto":
        p = Path(hint).expanduser()
        if not p.exists():
            raise FileNotFoundError(f"Shared library not found at explicit path: {p}")
        return str(p)
    repo_root = Path(__file__).resolve().parents[1]
    if sys.platform == "darwin":
        names = ("libotpx_core.dylib", "libotpx_core.so", "otpx_core.dll")
    elif sys.platform == "win32":
        names = ("otpx_core.dll", "libotpx_core.so", "libotpx_core.dylib")
    else:
        names = ("libotpx_core.so", "libotpx_core.dylib", "otpx_core.dll")
    for base in (repo_root / "target" / "release", Path("target/release")):
        for name in names:
            cand = base / name
            if cand.exists():
                return str(cand)
    raise FileNotFoundError(
        f"Could not locate libotpx_core shared library (hint={hint!r}). Run `cargo build --release --workspace` first."
    )
