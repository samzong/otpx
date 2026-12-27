use crate::candidates::{KIND_ALNUM_UPPER, KIND_ALPHA_MIXED, KIND_DIGIT, KIND_GROUPED};
use crate::normalize::{ascii_lower, is_ascii_alpha, is_ascii_digit, is_ascii_lower, is_ascii_upper};
use crate::scanner::{
    FLAG_BOLD, FLAG_CODE_DUMP, FLAG_HEADING, FLAG_LARGE_FONT, FLAG_LETTER_SPACE, FLAG_LINK,
    FLAG_MONO, FLAG_XLARGE_FONT,
};
use crate::Workspace;
use crate::features::ln1p_approx;

fn slice_contains_pat(chars: &[char], pat: &str) -> bool {
    let mut pat_buf = [0u32; 40];
    let mut plen = 0usize;
    for ch in pat.chars() {
        if plen < 40 {
            pat_buf[plen] = ascii_lower(ch) as u32;
            plen += 1;
        }
    }
    if plen == 0 || plen > chars.len() {
        return false;
    }
    let last = chars.len() - plen;
    for i in 0..=last {
        let mut ok = true;
        for k in 0..plen {
            if (ascii_lower(chars[i + k]) as u32) != pat_buf[k] {
                ok = false;
                break;
            }
        }
        if ok {
            return true;
        }
    }
    false
}

fn slice_contains_any(chars: &[char], pats: &[&str]) -> bool {
    let n = chars.len();
    if n == 0 {
        return false;
    }
    if n > 448 {
        for &p in pats {
            if slice_contains_pat(chars, p) {
                return true;
            }
        }
        return false;
    }
    let mut lc = [0u32; 448];
    let mut ascii_mask: u128 = 0;
    let mut has_non_ascii = false;
    for i in 0..n {
        let v = ascii_lower(chars[i]) as u32;
        lc[i] = v;
        if v < 128 {
            ascii_mask |= 1u128 << v;
        } else {
            has_non_ascii = true;
        }
    }
    for &pat in pats {
        let pb = pat.as_bytes();
        if pb.is_empty() {
            continue;
        }
        let b0 = pb[0];
        if b0 < 128 {
            let lb0 = if b0 >= b'A' && b0 <= b'Z' { b0 + 32 } else { b0 };
            if (ascii_mask & (1u128 << lb0)) == 0 {
                continue;
            }
        } else if !has_non_ascii {
            continue;
        }
        let mut pat_buf = [0u32; 40];
        let mut plen = 0usize;
        let mut possible = true;
        for ch in pat.chars() {
            if plen >= 40 {
                break;
            }
            let lv = ascii_lower(ch) as u32;
            if lv < 128 {
                if (ascii_mask & (1u128 << lv)) == 0 {
                    possible = false;
                    break;
                }
            } else if !has_non_ascii {
                possible = false;
                break;
            }
            pat_buf[plen] = lv;
            plen += 1;
        }
        if !possible || plen == 0 || plen > n {
            continue;
        }
        let first = pat_buf[0];
        let last = n - plen;
        for i in 0..=last {
            if lc[i] != first {
                continue;
            }
            let mut ok = true;
            for k in 1..plen {
                if lc[i + k] != pat_buf[k] {
                    ok = false;
                    break;
                }
            }
            if ok {
                return true;
            }
        }
    }
    false
}

const ID_PREFIX_PATS: &[&str] = &[
    "order", "ticket", "ticket number", "issue", "pull request", "pr ", "case", "case number",
    "reference", "support reference", "ref ", "ref:", "protocolo",
    "invoice", "receipt", "booking", "reservation", "tracking", "meeting id", "webinar id",
    "room id", "error", "status", "port", "line ", "commit", "build", "pedido", "factura",
    "reembolso", "referencia", "message from", "sms from", "text from", "call from", "voicemail from",
    "订单", "单号", "工单", "退款", "发票", "账单", "会议",
    "注文", "予約", "주문", "주문번호", "예약번호", "사건번호", "접수번호",
    "관리번호", "관리 번호", "사건 번호", "주문 번호", "예약 번호", "접수 번호", "참조 번호", "일련번호", "일련 번호",
    "编号", "序列号", "参考号", "流水号", "事件号", "予約番号", "注文番号", "受付番号", "管理番号", "照会番号",
];

const NEGATION_PATS: &[&str] = &[
    "no code required", "no code is required", "no verification code", "not required",
    "no passcode needed", "no passcode required", "without a code", "without entering",
    "no need to enter", "no typing required", "not a sign-in code", "not a verification code",
    "no sign-in code", "no one-time code", "sign in with one click",
    "无需输入", "无需验证码", "无需填写", "不需要输入", "不需要验证码",
    "不用输入", "不用填", "不要输入", "コード不要", "コードは不要", "인증번호가 필요",
    "kein code erforderlich", "aucun code requis", "no se requiere", "não é necessário código",
    "no code in this", "contains no code", "does not contain a code",
    "没有验证码", "没有登录验证码", "没有校验码", "没有动态码", "不含验证码", "不包含验证码", "并无验证码", "未包含验证码",
    "書かれていません", "記載されていません", "含まれていません", "コードはありません", "番号はありません", "番号は不要",
    "코드가 없습니다", "인증번호가 없습니다", "필요하지 않습니다",
    "필요가 없습니다", "필요 없습니다", "입력하지 않아도", "입력하실 필요", "不是验证码", "不是登录验证码",
    "pas de code", "ne contient pas de code", "no contiene código", "no contiene codigo",
    "sem código", "sem codigo", "enthält keinen code",
];

const MEETING_PATS: &[&str] = &[
    "zoom", "meeting id", "join zoom", "join meeting", "microsoft teams", "webex",
    "google meet", "calendar invite", "invitation:", "webinar", "会议号", "入会密码",
    "腾讯会议", "飞书会议", "ミーティング", "회의 id",
];

const COMMERCE_DEV_PATS: &[&str] = &[
    "refund", "reembolso", "remboursement", "rückerstattung", "invoice", "receipt",
    "your order", "order confirmation", "shipment", "delivered", "tracking number",
    "booking confirmed", "reservation", "pull request", "merged", "workflow run",
    "pipeline failed", "stack trace", "traceback",
    "support ticket", "ticket #", "ticket number", "case #", "case number", "helpdesk", "trouble receiving",
    "promo", "coupon", "discount", "checkout", "% off", "remise", "panier", "rabatt",
    "gutschein", "descuento", "cupón", "desconto", "cupom",
    "账单", "发票", "退款", "订单", "收据", "优惠", "折扣",
    "請求書", "領収書", "返金", "クーポン", "割引", "환불", "영수증", "주문", "할인", "쿠폰",
    "github]", "gitlab]", "sentry]", "issue #", "pr #", "bug #", "reproduction",
    "steps to reproduce", "test fixture", "error code", "status code", "exit code", "exception:",
    "予約", "注文", "発送", "出荷", "出库", "发货", "物流", "运单", "预订", "行程",
    "failure", "webhook", "certificate", "nota fiscal", "fatura", "factura", "pedido", "bestellung", "commande",
    "kupon", "indirim", "kampanya", "sconto", "buono", "скидк", "купон", "промокод", "mã giảm", "khuyến mãi", "خصم", "قسيمة",
];

const IMM_FROM_PATS: &[&str] = &["from ", "来自"];

const OTP_CUE_PATS: &[&str] = &[
    "verification code", "verification pin", "verification number", "verification token",
    "verification:", "verify code", "code to verify", "verify with code",
    "security code", "login code", "sign-in code", "sign in code",
    "one-time", "one time", "otp", "2fa", "mfa", "auth code", "authentication code",
    "confirmation code", "access code", "your code", "this code", "code below", "code expires",
    "is your ", "sign-in token", "login token",
    "验证码", "驗證碼", "校验码", "校驗碼", "动态码", "安全码", "一次性", "登录码", "口令",
    "認証コード", "確認コード", "セキュリティコード", "ワンタイム", "暗証", "一時番号", "一時コード", "ログインコード",
    "인증번호", "인증 코드", "보안 코드", "확인 코드", "일회용",
    "bestätigungscode", "sicherheitscode", "einmal", "anmeldecode", "zugangscode",
    "código de verificación", "código de seguridad", "un solo uso", "código único", "codigo unico",
    "code de vérification", "code de sécurité", "usage unique", "code unique",
    "codice di verifica", "monouso",
    "código de verificação", "uso único", "uso unico", "codigo de uso", "codigo alfanumerico",
    "код подтверждения", "одноразов",
    "رمز التحقق", "مرة واحدة",
    "सत्यापन कोड", "kode verifikasi", "sekali pakai", "mã xác minh", "một lần",
    "doğrulama kodu", "tek kullanımlık",
    "kode otp", "kode masuk", "kode keamanan", "codigo de verificacao", "dogrulama kodu",
];

fn has_adjacent_amount_unit_time(chars: &[char], start: usize, end: usize) -> bool {
    let mut left = start;
    while left > 0 && chars[left - 1] == ' ' {
        left -= 1;
    }
    if left > 0 && matches!(chars[left - 1], '$' | '€' | '£' | '¥' | '₹' | '₩' | '₽') {
        return true;
    }
    let mut r = end;
    while r < chars.len() && chars[r] == ' ' {
        r += 1;
    }
    if r < chars.len() {
        if matches!(chars[r], '%' | '元' | '円' | '원' | '年' | '月' | '日') {
            return true;
        }
        let right = &chars[r..];
        const UNITS: &[&str] = &[
            "px", "em", "pt", "ms", "kb", "mb", "gb", "utc", "gmt", "usd", "eur", "gbp", "jpy",
            "cny", "rmb", "am", "pm", "hr", "hrs", "min", "mins", "sec", "days", "years",
            "second", "seconds", "minute", "minutes", "hour", "hours", "day", "week", "weeks",
            "秒", "分钟", "分鐘", "分", "小时", "小時", "時間", "天", "周", "초", "분", "시간",
            "sekunde", "sekunden", "minuten", "seconde", "secondes", "segundo", "segundos",
            "minuto", "minutos", "secondi", "minuti", "секунд", "минут", "ثانية", "دقيقة",
            "सेकंड", "मिनट", "detik", "menit", "giây", "phút", "saniye", "dakika",
        ];
        for &u in UNITS {
            let ulen = u.chars().count();
            if right.len() >= ulen && slice_contains_pat(&right[..ulen], u) {
                if right.len() == ulen || !is_ascii_alpha(right[ulen]) {
                    return true;
                }
            }
        }
    }
    false
}

fn inline_sentence(body: &[char], start: usize, end: usize) -> Option<&[char]> {
    let stop = |c: &char| matches!(c, '.' | '!' | '?' | '。' | '！' | '？' | '।');
    let left = start.saturating_sub(96);
    let right = (end + 96).min(body.len());
    let begin = left + body[left..start].iter().rposition(stop)? + 1;
    let prefix = &body[begin..start];
    if prefix.contains(&'\n') || !prefix.iter().any(|c| c.is_alphabetic()) {
        return None;
    }
    let finish = body[end..right].iter().position(|c| stop(c) || *c == '\n');
    Some(&body[begin..finish.map_or(right, |i| end + i)])
}

pub fn extract_struct_features(ws: &mut Workspace, is_html: bool, is_complete: bool) {
    let k_raw = ws.cand_count.min(48) as f32;
    let body_denom = if ws.body_len > 0 { ws.body_len as f32 } else { 1.0 };

    let subj_slice = &ws.subj_chars[..ws.subj_len];
    let body_head = &ws.body_chars[..ws.body_len.min(420)];
    let doc_has_neg = slice_contains_any(subj_slice, NEGATION_PATS) || slice_contains_any(body_head, NEGATION_PATS);
    let doc_has_meeting = slice_contains_any(subj_slice, MEETING_PATS) || slice_contains_any(body_head, MEETING_PATS);
    let doc_has_comm_dev = slice_contains_any(subj_slice, COMMERCE_DEV_PATS) || slice_contains_any(body_head, COMMERCE_DEV_PATS);
    let subj_has_otp = slice_contains_any(subj_slice, OTP_CUE_PATS)
        || (!doc_has_meeting && slice_contains_pat(subj_slice, "passcode"));
    let head_has_otp = !doc_has_meeting
        && !doc_has_comm_dev
        && !doc_has_neg
        && (slice_contains_any(body_head, OTP_CUE_PATS) || slice_contains_pat(body_head, "passcode"));

    let mut max_sal: u8 = 0;
    for i in 0..ws.cand_count {
        let sal = ws.candidates[i].salience_score();
        if sal > max_sal {
            max_sal = sal;
        }
    }

    for i in 0..ws.cand_count {
        let c = ws.candidates[i];
        let f = &mut ws.features[i];
        for v in f.iter_mut() {
            *v = 0.0;
        }
        let len = c.len as usize;
        let len_f = len as f32;

        let mut digits = 0u32;
        let mut seen = [false; 128];
        let mut uniq = 0u32;
        let mut switches = 0u32;
        let mut prev_cls = 0u8;
        let mut num_val = 0u32;
        for idx in 0..len {
            let ch = c.bytes[idx] as char;
            if is_ascii_digit(ch) {
                digits += 1;
                num_val = num_val * 10 + (c.bytes[idx] - b'0') as u32;
            }
            let b = c.bytes[idx] as usize;
            if b < 128 && !seen[b] {
                seen[b] = true;
                uniq += 1;
            }
            let cls = if is_ascii_digit(ch) {
                1
            } else if is_ascii_upper(ch) {
                2
            } else if is_ascii_lower(ch) {
                3
            } else {
                0
            };
            if idx > 0 && cls != prev_cls {
                switches += 1;
            }
            prev_cls = cls;
        }

        let is_pure_digit = c.kind == KIND_DIGIT || c.kind == KIND_GROUPED;
        let looks_year_or_round = is_pure_digit
            && ((len == 4 && (1900..=2099).contains(&num_val))
                || (len >= 4 && (num_val % 1000 == 0 || (len == 4 && num_val % 100 == 0))));

        let block_non_ws = if c.seen_in_body && (c.block_id as usize) < ws.block_count {
            ws.block_non_ws[c.block_id as usize] as f32
        } else {
            len_f
        };

        let st = c.best_style;
        let in_heading = if (st & FLAG_HEADING) != 0 { 1.0 } else { 0.0 };
        let in_large = if (st & FLAG_LARGE_FONT) != 0 { 1.0 } else { 0.0 };
        let in_xlarge = if (st & FLAG_XLARGE_FONT) != 0 { 1.0 } else { 0.0 };
        let has_ls = if (st & FLAG_LETTER_SPACE) != 0 { 1.0 } else { 0.0 };
        let is_bold = if (st & FLAG_BOLD) != 0 { 1.0 } else { 0.0 };
        let is_mono = if (st & FLAG_MONO) != 0 { 1.0 } else { 0.0 };
        let in_link = if (st & FLAG_LINK) != 0 { 1.0 } else { 0.0 };
        let in_code_dump = if (st & FLAG_CODE_DUMP) != 0 { 1.0 } else { 0.0 };
        let sole_block = if c.sole_block { 1.0 } else { 0.0 };
        let sole_line = if c.sole_line { 1.0 } else { 0.0 };
        let is_isolated_hero = if c.sole_block && (in_large > 0.0 || in_xlarge > 0.0 || in_heading > 0.0 || has_ls > 0.0 || is_bold > 0.0) {
            1.0
        } else {
            0.0
        };
        let is_top_salience = if max_sal > 0 && c.salience_score() == max_sal { 1.0 } else { 0.0 };

        let (adj_id, adj_amt, local_neg, local_otp) = if c.seen_in_body {
            let bs = (c.body_start as usize).min(ws.body_len);
            let be = (c.body_end as usize).min(ws.body_len);
            let id_left = &ws.body_chars[bs.saturating_sub(36)..bs];
            let imm_left = &ws.body_chars[bs.saturating_sub(8)..bs];
            let local_win = &ws.body_chars[bs.saturating_sub(96)..(be + 96).min(ws.body_len)];
            let id_here = c.preceded_by_hash || slice_contains_any(id_left, ID_PREFIX_PATS) || slice_contains_any(imm_left, IMM_FROM_PATS);
            let neg_here = doc_has_neg || slice_contains_any(local_win, NEGATION_PATS);
            let hdr_otp_ok = !doc_has_meeting
                && !doc_has_comm_dev
                && (bs < 520 || is_isolated_hero > 0.0 || c.seen_in_subject);
            let sentence = if c.kind == KIND_DIGIT && !c.sole_line && !c.sole_block {
                inline_sentence(&ws.body_chars[..ws.body_len], bs, be)
            } else {
                None
            };
            let cue_window = sentence.unwrap_or(local_win);
            let otp_here = !neg_here
                && !id_here
                && ((hdr_otp_ok && (subj_has_otp || (sentence.is_none() && head_has_otp)))
                    || slice_contains_any(cue_window, OTP_CUE_PATS)
                    || (!doc_has_meeting && slice_contains_pat(cue_window, "passcode")));
            (
                id_here,
                has_adjacent_amount_unit_time(&ws.body_chars[..ws.body_len], bs, be),
                neg_here,
                otp_here,
            )
        } else {
            let ss = (c.subj_start as usize).min(ws.subj_len);
            let se = (c.subj_end as usize).min(ws.subj_len);
            let id_left = &ws.subj_chars[ss.saturating_sub(36)..ss];
            let imm_left = &ws.subj_chars[ss.saturating_sub(8)..ss];
            let id_here = c.preceded_by_hash || slice_contains_any(id_left, ID_PREFIX_PATS) || slice_contains_any(imm_left, IMM_FROM_PATS);
            (
                id_here,
                has_adjacent_amount_unit_time(&ws.subj_chars[..ws.subj_len], ss, se),
                doc_has_neg,
                !doc_has_neg && !id_here && subj_has_otp,
            )
        };

        f[11] = len_f;
        f[12] = if len_f >= 6.0 { len_f - 6.0 } else { 6.0 - len_f };
        f[13] = if is_pure_digit { 1.0 } else { 0.0 };
        f[14] = if c.kind == KIND_GROUPED { 1.0 } else { 0.0 };
        f[15] = if c.kind == KIND_ALNUM_UPPER { 1.0 } else { 0.0 };
        f[16] = if c.kind == KIND_ALPHA_MIXED { 1.0 } else { 0.0 };
        f[17] = if c.is_title_case { 1.0 } else { 0.0 };
        f[18] = if len > 0 && c.bytes[0] == b'0' { 1.0 } else { 0.0 };
        f[19] = if len > 0 { uniq as f32 / len_f } else { 0.0 };
        f[20] = if len > 1 { switches as f32 / (len - 1) as f32 } else { 0.0 };
        f[21] = if len > 0 { digits as f32 / len_f } else { 0.0 };
        f[22] = if looks_year_or_round { 1.0 } else { 0.0 };
        f[23] = if len == 6 { 1.0 } else { 0.0 };
        f[24] = if len == 4 { 1.0 } else { 0.0 };
        f[25] = if len == 5 { 1.0 } else { 0.0 };
        f[26] = if len == 8 { 1.0 } else { 0.0 };

        f[27] = sole_block;
        f[28] = sole_line;
        f[29] = ln1p_approx(block_non_ws);
        f[30] = in_heading;
        f[31] = in_large;
        f[32] = in_xlarge;
        f[33] = has_ls;
        f[34] = is_bold;
        f[35] = is_mono;
        f[36] = in_link;
        f[37] = in_code_dump;
        f[38] = is_isolated_hero;
        f[39] = sole_block + in_heading + in_large + has_ls + is_bold + is_mono;
        f[40] = is_top_salience;

        f[41] = if c.seen_in_subject { 1.0 } else { 0.0 };
        f[42] = if c.seen_in_body { 1.0 } else { 0.0 };
        f[43] = if c.seen_in_subject && c.seen_in_body { 1.0 } else { 0.0 };
        f[44] = c.occurrence_count.min(5) as f32;
        f[45] = if c.seen_in_body { (c.body_start as f32 / body_denom).min(1.0) } else { 0.0 };
        f[46] = ln1p_approx(k_raw);
        f[47] = if c.preceded_by_g_dash { 1.0 } else { 0.0 };
        f[48] = if adj_id { 1.0 } else { 0.0 };
        f[49] = if adj_amt { 1.0 } else { 0.0 };
        f[50] = if local_neg { 1.0 } else { 0.0 };
        f[51] = if doc_has_meeting { 1.0 } else { 0.0 };
        f[52] = if doc_has_comm_dev { 1.0 } else { 0.0 };
        f[53] = if local_otp { 1.0 } else { 0.0 };
        f[54] = if is_html { 1.0 } else { 0.0 };
        f[55] = if is_complete { 1.0 } else { 0.0 };
    }
}
