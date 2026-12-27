#![cfg_attr(not(feature = "std"), no_std)]

pub mod bloom;
pub mod candidates;
pub mod features;
pub mod ffi;
pub mod mask;
pub mod model;
pub mod normalize;
pub mod scanner;
pub mod weights;

mod features_struct;
mod mask_patterns;
mod scanner_css;
mod scanner_plain;

pub use candidates::{Candidate, MAX_CANDIDATES, MAX_CODE_LEN};
pub use features::{NUM_CHANNELS, NUM_DENSE, NUM_HASH_FEATURES, NUM_STRUCT_DENSE};
pub use model::{Decision, ModelError, ModelView};
pub use scanner::{
    FLAG_BOLD, FLAG_CODE_DUMP, FLAG_HEADING, FLAG_LARGE_FONT, FLAG_LETTER_SPACE, FLAG_LINK,
    FLAG_MONO, FLAG_XLARGE_FONT, MAX_BLOCKS, MAX_FROM_CHARS, MAX_SUBJ_CHARS, MAX_TEXT_CHARS,
    URL_PLACEHOLDER,
};

pub const MASK_BYTES: usize = MAX_TEXT_CHARS / 8;
pub const SUBJ_MASK_BYTES: usize = MAX_SUBJ_CHARS / 8;

pub struct Workspace {
    pub body_chars: [char; MAX_TEXT_CHARS],
    pub body_styles: [u8; MAX_TEXT_CHARS],
    pub body_blocks: [u16; MAX_TEXT_CHARS],
    pub body_len: usize,
    pub body_truncated: bool,
    pub block_start: [u16; MAX_BLOCKS],
    pub block_end: [u16; MAX_BLOCKS],
    pub block_non_ws: [u16; MAX_BLOCKS],
    pub block_label: [u16; MAX_BLOCKS],
    pub block_count: usize,
    pub body_mask: [u8; MASK_BYTES],

    pub subj_chars: [char; MAX_SUBJ_CHARS],
    pub subj_len: usize,
    pub subj_truncated: bool,
    pub subj_mask: [u8; SUBJ_MASK_BYTES],

    pub from_chars: [char; MAX_FROM_CHARS],
    pub from_len: usize,

    pub candidates: [Candidate; MAX_CANDIDATES],
    pub cand_count: usize,
    pub features: [[f32; NUM_DENSE]; MAX_CANDIDATES],
    pub scores: [f32; MAX_CANDIDATES],
}

impl Default for Workspace {
    fn default() -> Self {
        Self::new()
    }
}

impl Workspace {
    pub const fn new() -> Self {
        Self {
            body_chars: ['\0'; MAX_TEXT_CHARS],
            body_styles: [0; MAX_TEXT_CHARS],
            body_blocks: [0; MAX_TEXT_CHARS],
            body_len: 0,
            body_truncated: false,
            block_start: [0; MAX_BLOCKS],
            block_end: [0; MAX_BLOCKS],
            block_non_ws: [0; MAX_BLOCKS],
            block_label: [0; MAX_BLOCKS],
            block_count: 0,
            body_mask: [0; MASK_BYTES],

            subj_chars: ['\0'; MAX_SUBJ_CHARS],
            subj_len: 0,
            subj_truncated: false,
            subj_mask: [0; SUBJ_MASK_BYTES],

            from_chars: ['\0'; MAX_FROM_CHARS],
            from_len: 0,

            candidates: [Candidate::EMPTY; MAX_CANDIDATES],
            cand_count: 0,
            features: [[0.0; NUM_DENSE]; MAX_CANDIDATES],
            scores: [0.0; MAX_CANDIDATES],
        }
    }

    pub fn prepare(
        &mut self,
        subject: &str,
        from: &str,
        body: &str,
        is_html: bool,
        is_complete: bool,
        bloom: Option<(&[u8], u16)>,
    ) {
        self.body_len = 0;
        self.body_truncated = !is_complete;
        self.block_count = 0;
        self.subj_len = 0;
        self.subj_truncated = false;
        self.from_len = 0;
        self.cand_count = 0;
        for b in self.body_mask.iter_mut() {
            *b = 0;
        }
        for b in self.subj_mask.iter_mut() {
            *b = 0;
        }

        scanner::scan_from_roles(from, self);
        scanner::scan_subject(subject, self);
        if is_html {
            scanner::scan_html(body, self);
        } else {
            scanner::scan_plain(body, self);
        }
        scanner_plain::strip_reply(self);
        mask::build_mask(&self.subj_chars[..self.subj_len], &mut self.subj_mask);
        mask::build_mask(&self.body_chars[..self.body_len], &mut self.body_mask);
        candidates::extract_candidates(self, is_complete, bloom);
        features::extract_struct_features(self, is_html, is_complete);
    }

    pub fn extract<'a>(
        &'a mut self,
        model: &ModelView<'_>,
        subject: &str,
        from: &str,
        body: &str,
        is_html: bool,
        is_complete: bool,
    ) -> Decision<'a> {
        self.prepare(
            subject,
            from,
            body,
            is_html,
            is_complete,
            Some((model.bloom, model.bloom_k)),
        );
        self.score_and_decide(model)
    }

    pub fn score_and_decide<'a>(&'a mut self, model: &ModelView<'_>) -> Decision<'a> {
        if self.cand_count == 0 {
            return Decision {
                code: None,
                s1: f32::NEG_INFINITY,
                s2: f32::NEG_INFINITY,
                margin: 0.0,
                prob: 0.0,
                candidate_count: 0,
                abstained: true,
                best_index: None,
            };
        }

        let intent_score = features::compute_mail_intent_score(self, model);
        let mut h_scores = [[0.0f32; NUM_CHANNELS]; MAX_CANDIDATES];
        for i in 0..self.cand_count {
            h_scores[i] = features::compute_candidate_channel_scores(self, i, intent_score, model);
        }
        features::finalize_hash_features(self, &h_scores[..self.cand_count]);

        let mut best_idx = 0usize;
        let mut s1 = f32::NEG_INFINITY;
        let mut s2 = f32::NEG_INFINITY;
        for i in 0..self.cand_count {
            let score = model.score_features(&self.features[i]);
            self.scores[i] = score;
            if score > s1 {
                s2 = s1;
                s1 = score;
                best_idx = i;
            } else if score > s2 {
                s2 = score;
            }
        }

        let max_logit = if model.null_logit > s1 { model.null_logit } else { s1 };
        let mut z = features::exp_approx(model.null_logit - max_logit);
        for i in 0..self.cand_count {
            z += features::exp_approx(self.scores[i] - max_logit);
        }
        let prob = if z > 0.0 {
            features::exp_approx(s1 - max_logit) / z
        } else {
            0.0
        };

        let margin = if self.cand_count <= 1 {
            f32::INFINITY
        } else {
            s1 - s2
        };

        let pass_prob = prob >= model.prob_threshold;
        let pass_margin = self.cand_count <= 1 || margin >= model.margin_threshold;
        let leader = &self.features[best_idx];
        let quantity = leader[13] > 0.0 && leader[49] > 0.0 && leader[27] == 0.0;
        if pass_prob && pass_margin && !quantity {
            let c = &self.candidates[best_idx];
            let s = core::str::from_utf8(&c.bytes[..c.len as usize]).unwrap_or("");
            Decision {
                code: Some(s),
                s1,
                s2,
                margin,
                prob,
                candidate_count: self.cand_count,
                abstained: false,
                best_index: Some(best_idx),
            }
        } else {
            Decision {
                code: None,
                s1,
                s2,
                margin,
                prob,
                candidate_count: self.cand_count,
                abstained: true,
                best_index: Some(best_idx),
            }
        }
    }
}

pub fn extract_default<'a>(
    subject: &str,
    from: &str,
    body: &str,
    is_html: bool,
    is_complete: bool,
    ws: &'a mut Workspace,
) -> Decision<'a> {
    match ModelView::parse(weights::DEFAULT_MODEL_BYTES) {
        Ok(model) => ws.extract(&model, subject, from, body, is_html, is_complete),
        Err(_) => Decision {
            code: None,
            s1: f32::NEG_INFINITY,
            s2: f32::NEG_INFINITY,
            margin: 0.0,
            prob: 0.0,
            candidate_count: 0,
            abstained: true,
            best_index: None,
        },
    }
}

#[cfg(all(not(feature = "std"), not(test)))]
#[panic_handler]
fn panic(_info: &core::panic::PanicInfo<'_>) -> ! {
    loop {}
}
