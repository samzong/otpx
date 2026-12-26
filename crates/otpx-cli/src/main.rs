use otpx_core::model::ModelView;
use otpx_core::weights::DEFAULT_MODEL_BYTES;
use otpx_core::Workspace;
use std::env;
use std::fs;
use std::time::Instant;

fn parse_json_str(s: &str) -> Option<(String, &str)> {
    let bytes = s.as_bytes();
    if bytes.first()? != &b'"' {
        return None;
    }
    let mut out = String::new();
    let mut i = 1;
    while i < bytes.len() {
        let b = bytes[i];
        if b == b'"' {
            return Some((out, &s[i + 1..]));
        }
        if b == b'\\' {
            i += 1;
            if i >= bytes.len() {
                return None;
            }
            match bytes[i] {
                b'"' => out.push('"'),
                b'\\' => out.push('\\'),
                b'/' => out.push('/'),
                b'b' => out.push('\x08'),
                b'f' => out.push('\x0c'),
                b'n' => out.push('\n'),
                b'r' => out.push('\r'),
                b't' => out.push('\t'),
                b'u' => {
                    if i + 4 >= bytes.len() {
                        return None;
                    }
                    let hex = &s[i + 1..i + 5];
                    let code = u32::from_str_radix(hex, 16).ok()?;
                    i += 4;
                    if (0xD800..=0xDBFF).contains(&code)
                        && i + 6 < bytes.len()
                        && &bytes[i + 1..i + 3] == b"\\u"
                    {
                        let lo = u32::from_str_radix(&s[i + 3..i + 7], 16).ok()?;
                        if (0xDC00..=0xDFFF).contains(&lo) {
                            let cp = 0x10000 + (((code - 0xD800) << 10) | (lo - 0xDC00));
                            out.push(char::from_u32(cp)?);
                            i += 6;
                        } else {
                            return None;
                        }
                    } else {
                        out.push(char::from_u32(code)?);
                    }
                }
                _ => return None,
            }
            i += 1;
        } else {
            let ch = s[i..].chars().next()?;
            out.push(ch);
            i += ch.len_utf8();
        }
    }
    None
}

fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 2);
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

#[derive(Clone)]
enum JVal {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<JVal>),
    Obj(Vec<(String, JVal)>),
}

impl JVal {
    fn get(&self, key: &str) -> Option<&JVal> {
        if let JVal::Obj(entries) = self {
            for (k, v) in entries {
                if k == key {
                    return Some(v);
                }
            }
        }
        None
    }
    fn as_str(&self) -> Option<&str> {
        if let JVal::Str(s) = self {
            Some(s)
        } else {
            None
        }
    }
    fn as_bool(&self) -> Option<bool> {
        if let JVal::Bool(b) = self {
            Some(*b)
        } else {
            None
        }
    }
    fn as_f64(&self) -> Option<f64> {
        if let JVal::Num(n) = self {
            Some(*n)
        } else {
            None
        }
    }
    fn as_arr(&self) -> Option<&[JVal]> {
        if let JVal::Arr(a) = self {
            Some(a)
        } else {
            None
        }
    }
}

fn skip_ws(mut s: &str) -> &str {
    s = s.trim_start_matches(|c: char| matches!(c, ' ' | '\t' | '\r' | '\n'));
    s
}

fn parse_jval(input: &str) -> Option<(JVal, &str)> {
    let s = skip_ws(input);
    let first = s.as_bytes().first()?;
    match first {
        b'"' => {
            let (st, rest) = parse_json_str(s)?;
            Some((JVal::Str(st), rest))
        }
        b'{' => {
            let mut rest = skip_ws(&s[1..]);
            let mut items = Vec::new();
            if let Some(r) = rest.strip_prefix('}') {
                return Some((JVal::Obj(items), r));
            }
            loop {
                rest = skip_ws(rest);
                let (k, r1) = parse_json_str(rest)?;
                rest = skip_ws(r1).strip_prefix(':')?;
                let (v, r2) = parse_jval(rest)?;
                items.push((k, v));
                rest = skip_ws(r2);
                if let Some(r) = rest.strip_prefix('}') {
                    return Some((JVal::Obj(items), r));
                }
                rest = rest.strip_prefix(',')?;
            }
        }
        b'[' => {
            let mut rest = skip_ws(&s[1..]);
            let mut items = Vec::new();
            if let Some(r) = rest.strip_prefix(']') {
                return Some((JVal::Arr(items), r));
            }
            loop {
                let (v, r1) = parse_jval(rest)?;
                items.push(v);
                rest = skip_ws(r1);
                if let Some(r) = rest.strip_prefix(']') {
                    return Some((JVal::Arr(items), r));
                }
                rest = rest.strip_prefix(',')?;
            }
        }
        b't' => Some((JVal::Bool(true), s.strip_prefix("true")?)),
        b'f' => Some((JVal::Bool(false), s.strip_prefix("false")?)),
        b'n' => Some((JVal::Null, s.strip_prefix("null")?)),
        b'-' | b'0'..=b'9' => {
            let mut end = 0;
            for (idx, b) in s.bytes().enumerate() {
                if matches!(b, b'-' | b'+' | b'.' | b'e' | b'E' | b'0'..=b'9') {
                    end = idx + 1;
                } else {
                    break;
                }
            }
            let num: f64 = s[..end].parse().ok()?;
            Some((JVal::Num(num), &s[end..]))
        }
        _ => None,
    }
}

fn check_golden(path: &str, model_bytes: &[u8]) -> Result<(), String> {
    let text = fs::read_to_string(path).map_err(|e| format!("read golden failed: {e}"))?;
    let (root, _) = parse_jval(&text).ok_or("invalid golden json")?;
    let cases = root
        .get("cases")
        .and_then(|v| v.as_arr())
        .ok_or("missing cases array")?;
    let model = ModelView::parse(model_bytes).map_err(|e| format!("model parse: {e:?}"))?;
    let mut ws = Box::new(Workspace::new());
    let mut failures = 0usize;

    for case in cases {
        let id = case.get("id").and_then(|v| v.as_str()).unwrap_or("?");
        let subject = case.get("subject").and_then(|v| v.as_str()).unwrap_or("");
        let from = case.get("from").and_then(|v| v.as_str()).unwrap_or("");
        let body = case.get("body").and_then(|v| v.as_str()).unwrap_or("");
        let is_html = case.get("is_html").and_then(|v| v.as_bool()).unwrap_or(false);
        let is_complete = case
            .get("is_complete")
            .and_then(|v| v.as_bool())
            .unwrap_or(true);
        let dec = ws.extract(&model, subject, from, body, is_html, is_complete);
        let dec_code = dec.code.map(String::from);
        let dec_s1 = dec.s1;
        let dec_s2 = dec.s2;
        let dec_margin = dec.margin;
        let dec_prob = dec.prob;
        let dec_k = dec.candidate_count;

        if let Some(exp) = case.get("expect_candidates").and_then(|v| v.as_arr()) {
            let mut got = Vec::new();
            for i in 0..ws.cand_count {
                let c = &ws.candidates[i];
                got.push(std::str::from_utf8(&c.bytes[..c.len as usize]).unwrap_or("").to_string());
            }
            let want: Vec<String> = exp
                .iter()
                .filter_map(|v| v.as_str().map(String::from))
                .collect();
            if got != want {
                eprintln!("[FAIL] {id}: candidates got={got:?} want={want:?}");
                failures += 1;
                continue;
            }
        }
        if let Some(exp_code) = case.get("expect_code") {
            let want = match exp_code {
                JVal::Null => None,
                JVal::Str(s) => Some(s.as_str()),
                _ => None,
            };
            if dec_code.as_deref() != want {
                eprintln!(
                    "[FAIL] {id}: code got={:?} want={want:?} s1={} s2={} margin={}",
                    dec_code, dec_s1, dec_s2, dec_margin
                );
                failures += 1;
                continue;
            }
        }
        if let Some(exp_s1) = case.get("expect_s1").and_then(|v| v.as_f64()) {
            if (dec_s1 as f64 - exp_s1).abs() > 1e-4 {
                eprintln!("[FAIL] {id}: s1 got={} want={exp_s1}", dec_s1);
                failures += 1;
                continue;
            }
        }
        if let Some(exp_dense) = case.get("expect_first_dense").and_then(|v| v.as_arr()) {
            if ws.cand_count == 0 {
                eprintln!("[FAIL] {id}: missing candidate for expect_first_dense");
                failures += 1;
                continue;
            }
            for (di, ev) in exp_dense.iter().enumerate() {
                if let Some(w) = ev.as_f64() {
                    let g = ws.features[0][di] as f64;
                    if (g - w).abs() > 1e-4 {
                        eprintln!("[FAIL] {id}: dense[{di}] got={g} want={w}");
                        failures += 1;
                        break;
                    }
                }
            }
        }
        println!(
            "[OK] {id}: code={:?} k={} s1={:.5} s2={:.5} margin={:.5} prob={:.5}",
            dec_code, dec_k, dec_s1, dec_s2, dec_margin, dec_prob
        );
    }

    if failures > 0 {
        Err(format!("{failures} golden vector failures"))
    } else {
        println!("GOLDEN_PASS: {} cases", cases.len());
        Ok(())
    }
}

fn dump_golden(path: &str, model_bytes: &[u8]) -> Result<(), String> {
    let text = fs::read_to_string(path).map_err(|e| format!("read golden failed: {e}"))?;
    let (root, _) = parse_jval(&text).ok_or("invalid golden json")?;
    let cases = root
        .get("cases")
        .and_then(|v| v.as_arr())
        .ok_or("missing cases array")?;
    let model = ModelView::parse(model_bytes).map_err(|e| format!("model parse: {e:?}"))?;
    let mut ws = Box::new(Workspace::new());
    println!("{{\n  \"model_bytes\": {},\n  \"cases\": [", model_bytes.len());
    for (ci, case) in cases.iter().enumerate() {
        let id = case.get("id").and_then(|v| v.as_str()).unwrap_or("?");
        let subject = case.get("subject").and_then(|v| v.as_str()).unwrap_or("");
        let from = case.get("from").and_then(|v| v.as_str()).unwrap_or("");
        let body = case.get("body").and_then(|v| v.as_str()).unwrap_or("");
        let is_html = case.get("is_html").and_then(|v| v.as_bool()).unwrap_or(false);
        let is_complete = case
            .get("is_complete")
            .and_then(|v| v.as_bool())
            .unwrap_or(true);
        let dec = ws.extract(&model, subject, from, body, is_html, is_complete);
        let dec_code = dec.code.map(String::from);
        let dec_abstained = dec.abstained;
        let dec_k = dec.candidate_count;
        let dec_s1 = dec.s1;
        let dec_s2 = dec.s2;
        let dec_margin = dec.margin;
        let dec_prob = dec.prob;
        let mut cands = Vec::new();
        for i in 0..ws.cand_count {
            let c = &ws.candidates[i];
            cands.push(format!(
                "\"{}\"",
                json_escape(std::str::from_utf8(&c.bytes[..c.len as usize]).unwrap_or(""))
            ));
        }
        let code_json = match &dec_code {
            Some(c) => format!("\"{}\"", json_escape(c)),
            None => "null".to_string(),
        };
        let s1_json = if dec_s1.is_finite() {
            format!("{:.6}", dec_s1)
        } else {
            "null".to_string()
        };
        let s2_json = if dec_s2.is_finite() {
            format!("{:.6}", dec_s2)
        } else {
            "null".to_string()
        };
        let margin_json = if dec_margin.is_finite() {
            format!("{:.6}", dec_margin)
        } else {
            "null".to_string()
        };
        let dense_json = if ws.cand_count > 0 {
            let vals: Vec<String> = ws.features[0].iter().map(|v| format!("{v:.6}")).collect();
            format!("[{}]", vals.join(","))
        } else {
            "[]".to_string()
        };
        let comma = if ci + 1 < cases.len() { "," } else { "" };
        println!(
            "    {{\"id\":\"{}\",\"code\":{},\"abstained\":{},\"k\":{},\"candidates\":[{}],\"s1\":{},\"s2\":{},\"margin\":{},\"prob\":{:.6},\"first_dense\":{}}}{}",
            json_escape(id),
            code_json,
            dec_abstained,
            dec_k,
            cands.join(","),
            s1_json,
            s2_json,
            margin_json,
            dec_prob,
            dense_json,
            comma
        );
    }
    println!("  ]\n}}");
    Ok(())
}

fn bench(model_bytes: &[u8], iters: usize) -> Result<(), String> {
    let model = ModelView::parse(model_bytes).map_err(|e| format!("model parse: {e:?}"))?;
    let mut ws = Box::new(Workspace::new());
    let samples: [(&str, &str, bool); 4] = [
        (
            "Your verification code is 482913",
            "<html><head><style>body{margin:0;color:#112233;font-family:Arial}</style></head><body><div style=\"display:none\">preheader 991122</div><p>Enter this code to sign in:</p><table><tr><td style=\"font-size:28px;letter-spacing:6px;font-weight:700\">482913</td></tr></table><p>This code expires in 10 minutes at 2026-07-28 15:03:09 UTC+08:00.</p><p>© 2015-2026 Example Inc. Order SOP.3338-4455-6677-88990 Total $19.99</p><a href=\"https://example.com/help?id=123456\">Help</a></body></html>",
            true,
        ),
        (
            "登录验证码",
            "您的登录验证码是 739104，请在5分钟内输入。切勿泄露给他人。",
            false,
        ),
        (
            "Verify your Notion account",
            "<html><body><h2>Sign in</h2><div style=\"font-family:monospace;font-size:24px\">RPkqwu</div><p>If you did not request this email, ignore it.</p></body></html>",
            true,
        ),
        (
            "[org/repo] Fix parser (#412)",
            "@@ -120,7 +120,9 @@\n- 120: let x = 4096;\n+ 121: let x = 8192;\ncommit a1b2c3d4e5f60718293a4b5c6d7e8f\nTotal refund: $49.99 (20% off)\n",
            false,
        ),
    ];
    for _ in 0..1000 {
        for (subj, body, html) in &samples {
            let _ = ws.extract(&model, subj, "", body, *html, true);
        }
    }
    let mut times_ns = Vec::with_capacity(iters);
    let mut sink = 0usize;
    for i in 0..iters {
        let (subj, body, html) = &samples[i % samples.len()];
        let t0 = Instant::now();
        let dec = ws.extract(&model, subj, "", body, *html, true);
        let dt = t0.elapsed().as_nanos() as u64;
        times_ns.push(dt);
        if let Some(c) = dec.code {
            sink = sink.wrapping_add(c.len());
        } else {
            sink = sink.wrapping_add(dec.candidate_count);
        }
    }
    times_ns.sort_unstable();
    let p50 = times_ns[iters / 2] as f64 / 1000.0;
    let p95 = times_ns[(iters * 95) / 100] as f64 / 1000.0;
    let p99 = times_ns[(iters * 99) / 100] as f64 / 1000.0;
    let max = *times_ns.last().unwrap_or(&0) as f64 / 1000.0;
    let mean = times_ns.iter().sum::<u64>() as f64 / (iters as f64 * 1000.0);
    println!(
        "BENCH iters={iters} model_bytes={} mean_us={mean:.2} p50_us={p50:.2} p95_us={p95:.2} p99_us={p99:.2} max_us={max:.2} sink={sink}",
        model_bytes.len()
    );
    Ok(())
}

fn main() {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 {
        eprintln!("usage: otpx-cli check-golden <path> [model.bin] | dump-golden <path> [model.bin] | bench [iters] [model.bin]");
        std::process::exit(2);
    }
    let res = match args[1].as_str() {
        "check-golden" => {
            let path = args.get(2).map(|s| s.as_str()).unwrap_or("contracts/golden_vectors.json");
            let mb = if let Some(mp) = args.get(3) {
                fs::read(mp).expect("read model")
            } else {
                DEFAULT_MODEL_BYTES.to_vec()
            };
            check_golden(path, &mb)
        }
        "dump-golden" => {
            let path = args.get(2).map(|s| s.as_str()).unwrap_or("contracts/golden_vectors.json");
            let mb = if let Some(mp) = args.get(3) {
                fs::read(mp).expect("read model")
            } else {
                DEFAULT_MODEL_BYTES.to_vec()
            };
            dump_golden(path, &mb)
        }
        "bench" => {
            let iters: usize = args.get(2).and_then(|s| s.parse().ok()).unwrap_or(20000);
            let mb = if let Some(mp) = args.get(3) {
                fs::read(mp).expect("read model")
            } else {
                DEFAULT_MODEL_BYTES.to_vec()
            };
            bench(&mb, iters)
        }
        _ => Err(format!("unknown cmd: {}", args[1])),
    };
    if let Err(e) = res {
        eprintln!("ERROR: {e}");
        std::process::exit(1);
    }
}
