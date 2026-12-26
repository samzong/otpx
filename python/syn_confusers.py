from __future__ import annotations

import random

from syn_helpers import BRANDS, Sample, make_noise, rand_code, rand_digits

CONFUSER_NEG_CATS = ["code_elsewhere", "expired_code", "split_pair", "reply_old_code"]
CONFUSER_NEG_WEIGHTS = [6, 6, 4, 6]


def _table(rows: list[tuple[str, str]]) -> str:
    cells = "".join(f"<tr><td>{k}</td><td>{v}</td></tr>" for k, v in rows)
    return f"<html><body><table>{cells}</table></body></html>"


def make_confuser_positive(rng: random.Random, idx: int) -> Sample:
    """Codes that share the mail with another number a reader would never copy."""
    brand, dom = rng.choice(BRANDS)
    gold, shown, _ = rand_code(rng)
    d4 = rand_digits(rng, 4, False)
    ref = rand_digits(rng, rng.choice([6, 7, 8]), False)
    while ref == gold or d4 == gold:
        ref, d4 = rand_digits(rng, 8, False), rand_digits(rng, 4, False)
    m = rng.choice([5, 10, 15])
    secs = rng.choice([300, 600, 900, 1200, 1800, 3600])
    cue = rng.choice(["verification code", "one-time passcode", "security code", "login code", "OTP"])
    subj = rng.choice([f"Your {cue}", f"{brand}: your {cue}", "Sign-in request", f"Confirm your {brand} sign-in"])
    is_html = rng.random() < 0.5
    mode = rng.choice(["card_tail", "ref_table", "expiry_seconds", "statement"])

    if mode == "card_tail":
        kind = rng.choice(["card", "account", "debit card", "credit card", "phone number"])
        tail = rng.choice([f"ending in {d4}", f"ending {d4}", f"ending with {d4}", f"(...{d4})", f"xxxx{d4}"])
        txt = rng.choice([
            f"Your {cue} for {kind} {tail} is {shown}. It is valid for {m} minutes.",
            f"The {cue} for your {kind} {tail} is {shown}. Never share it.",
            f"{shown} is your {brand} {cue} for the {kind} {tail}.",
            f"Use {shown} to approve the sign-in on your {kind} {tail}. Expires in {m} minutes.",
        ])
        body = f"<html><body><p>{txt}</p></body></html>" if is_html else txt
    elif mode == "ref_table":
        label = rng.choice(["Request ID", "Session ID", "Reference", "Case number", "Customer ID", "Ticket"])
        rows = [(label, ref), (cue[0].upper() + cue[1:], shown)]
        if rng.random() < 0.4:
            rows.reverse()
        if rng.random() < 0.5:
            rows.append(("Expires in", f"{m} minutes"))
        body = _table(rows) if is_html else "\n".join(f"{k}: {v}" for k, v in rows)
    elif mode == "statement":
        lead = rng.choice(["", f"We received a request to open your {brand} account. ", f"Hello from {brand}. ", f"Case reference {ref}\n\n"])
        tail = rng.choice(["", f" It works for {m} minutes.", " If you did not ask for it, ignore this email.", " This message is confidential and meant only for the person it was sent to."])
        txt = lead + rng.choice([
            f"Your {brand} {cue} is: {shown}.",
            f"Your {cue} is {shown}.",
            f"Your {cue}: {shown}",
            f"{shown} is your {brand} {cue}",
            f"Your {brand} {cue} is:\n\n{shown}\n\n",
        ]) + tail
        if rng.random() < 0.15:
            txt += " " + "\u034f \ufeff" * rng.randint(3, 12)
        body = "<html><body><p>" + txt.replace("\n\n", "</p><p>") + "</p></body></html>" if is_html else txt
    else:
        txt = rng.choice([
            f"Your {cue} is {shown}. It expires in {secs} seconds.",
            f"Enter this {cue} to sign in:\n\n{shown}\n\nThis code is valid for {secs} seconds.",
        ])
        body = "<html><body><p>" + txt.replace("\n\n", "</p><p>") + "</p></body></html>" if is_html else txt
    if mode != "ref_table" and not is_html and rng.random() < 0.4:
        body = f"{body}\n\n{make_noise(rng, brand, dom)}"
    return Sample(
        id=f"syn_pos_{idx}", group=dom, family=f"pos_{mode}", lang="en", kind="otp",
        subject=subj, sender=f"{rng.choice(['noreply', 'alerts', 'security'])}@{dom}", body=body,
        is_html=is_html, is_complete=True, gold_code=gold,
    )


def build_confuser_negative(rng: random.Random, cat: str, brand: str, dom: str, d4: str, d6: str, ts: str, is_html: bool, sender: str):
    """Sign-in wording around a number that is not a usable code."""
    cue = rng.choice(["verification code", "one-time passcode", "security code", "login code", "sign-in code"])
    secs = rng.choice([1200, 1500, 1800, 2400, 3600, 7200])
    subj = rng.choice([f"Your {cue}", f"Your {brand} {cue}"])
    if cat == "code_elsewhere":
        where = rng.choice([
            f"Open the {brand} app to see your {cue}.",
            f"Your {cue} is in the attached image.",
            f"We sent your {cue} by text message to the number ending in {d4}.",
            f"Your {cue} is ready in the authenticator app.",
        ])
        txt = where if d4 in where else f"{where} It is valid for {secs} seconds."
    elif cat == "expired_code":
        subj = rng.choice([subj, f"Your {brand} {cue} is no longer valid", f"{brand} sign-in timed out"])
        txt = rng.choice([
            f"The {cue} {d6} is no longer valid. Request a new one to sign in.",
            f"Your old {cue} was {d6}. It expired at {ts}.",
            f"{cue[0].upper() + cue[1:]} {d6} has already been used.",
            f"Your earlier {cue} ({d6}) was cancelled.",
        ])
    elif cat == "split_pair":
        # The two halves are separate candidates, so neither one is the whole code.
        other = rand_digits(rng, 4, False)
        sep = rng.choice([" - ", " – ", " / ", " | "])
        txt = f"Your {cue} is {d4}{sep}{other}."
    elif cat == "reply_old_code":
        is_html = False
        sender = f"{rng.choice(['sam', 'alex', 'office', 'team'])}@{dom}"
        prefix = rng.choice(["Re", "RE", "Fwd", "FW", "AW"])
        if rng.random() < 0.5:
            subj = f"{prefix}: {d6} is your {brand} {cue}"
            txt = rng.choice(["Thanks, that worked.", "Got it.", "Which account is this for?"])
        else:
            subj = f"{prefix}: {rng.choice(['Trouble signing in', 'Account access', f'Your {brand} {cue}'])}"
            txt = f"I still can't get in.\n\n{brand} <noreply@{dom}> wrote:\n\nYour {cue} is {d6}."
    else:
        return None
    body = f"<html><body><p>{txt}</p></body></html>" if is_html else txt
    return f"neg_{cat}", sender, subj, body, is_html, True
