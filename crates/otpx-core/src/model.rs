use crate::features::NUM_DENSE;

pub const MODEL_KIND_LINEAR: u8 = 0;
pub const MODEL_KIND_MLP12: u8 = 1;
pub const MODEL_KIND_GBDT: u8 = 2;
pub const HEADER_SIZE: usize = 64;
pub const MLP_HIDDEN: usize = 12;
pub const MODEL_VERSION: u16 = 2;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ModelError {
    TooShort,
    BadMagic,
    BadVersion,
    BadKind,
    InvalidLayout,
}

#[derive(Debug, Clone, Copy)]
pub struct Decision<'a> {
    pub code: Option<&'a str>,
    pub s1: f32,
    pub s2: f32,
    pub margin: f32,
    pub prob: f32,
    pub candidate_count: usize,
    pub abstained: bool,
    pub best_index: Option<usize>,
}

pub struct ModelView<'a> {
    pub model_kind: u8,
    pub hash_buckets: u32,
    pub num_dense: u32,
    pub num_trees: u16,
    pub max_depth: u16,
    pub hash_scale: f32,
    pub base_score: f32,
    pub null_logit: f32,
    pub prob_threshold: f32,
    pub margin_threshold: f32,
    pub bloom_k: u16,
    pub bloom: &'a [u8],
    pub hash_weights: &'a [i8],
    pub payload: &'a [u8],
}

#[inline]
fn read_u16(b: &[u8], off: usize) -> u16 {
    u16::from_le_bytes([b[off], b[off + 1]])
}

#[inline]
fn read_u32(b: &[u8], off: usize) -> u32 {
    u32::from_le_bytes([b[off], b[off + 1], b[off + 2], b[off + 3]])
}

#[inline]
fn read_f32(b: &[u8], off: usize) -> f32 {
    f32::from_le_bytes([b[off], b[off + 1], b[off + 2], b[off + 3]])
}

impl<'a> ModelView<'a> {
    pub fn parse(bytes: &'a [u8]) -> Result<Self, ModelError> {
        if bytes.len() < HEADER_SIZE {
            return Err(ModelError::TooShort);
        }
        if &bytes[0..4] != b"OTPX" {
            return Err(ModelError::BadMagic);
        }
        let version = read_u16(bytes, 4);
        if version != MODEL_VERSION {
            return Err(ModelError::BadVersion);
        }
        let model_kind = bytes[6];
        if model_kind > MODEL_KIND_GBDT {
            return Err(ModelError::BadKind);
        }
        let hash_buckets = read_u32(bytes, 8);
        if hash_buckets == 0 || !hash_buckets.is_power_of_two() {
            return Err(ModelError::InvalidLayout);
        }
        let num_dense = read_u32(bytes, 12);
        if num_dense as usize != NUM_DENSE {
            return Err(ModelError::InvalidLayout);
        }
        let num_trees = read_u16(bytes, 16);
        let max_depth = read_u16(bytes, 18);
        let hash_scale = read_f32(bytes, 20);
        let base_score = read_f32(bytes, 24);
        let null_logit = read_f32(bytes, 28);
        let prob_threshold = read_f32(bytes, 32);
        let margin_threshold = read_f32(bytes, 36);
        if !hash_scale.is_finite()
            || !base_score.is_finite()
            || !null_logit.is_finite()
            || !prob_threshold.is_finite()
            || !margin_threshold.is_finite()
        {
            return Err(ModelError::InvalidLayout);
        }
        let bloom_bytes = read_u16(bytes, 40) as usize;
        let bloom_k = read_u16(bytes, 42);

        let bloom_start = HEADER_SIZE;
        let bloom_end = bloom_start.checked_add(bloom_bytes).ok_or(ModelError::InvalidLayout)?;
        let hw_end = bloom_end.checked_add(hash_buckets as usize).ok_or(ModelError::InvalidLayout)?;
        if bytes.len() < hw_end {
            return Err(ModelError::TooShort);
        }
        let bloom = &bytes[bloom_start..bloom_end];
        let hw_u8 = &bytes[bloom_end..hw_end];
        let hash_weights = unsafe {
            core::slice::from_raw_parts(hw_u8.as_ptr() as *const i8, hw_u8.len())
        };
        let payload = &bytes[hw_end..];

        let expected = match model_kind {
            MODEL_KIND_LINEAR => (NUM_DENSE + 1) * 4,
            MODEL_KIND_MLP12 => (MLP_HIDDEN * NUM_DENSE + MLP_HIDDEN + MLP_HIDDEN + 1) * 4,
            MODEL_KIND_GBDT => {
                if max_depth == 0 || max_depth > 6 {
                    return Err(ModelError::InvalidLayout);
                }
                let internal = (1usize << max_depth) - 1;
                let leaves = 1usize << max_depth;
                (num_trees as usize) * (internal * 6 + leaves * 4)
            }
            _ => return Err(ModelError::BadKind),
        };
        if payload.len() < expected {
            return Err(ModelError::TooShort);
        }

        Ok(Self {
            model_kind,
            hash_buckets,
            num_dense,
            num_trees,
            max_depth,
            hash_scale,
            base_score,
            null_logit,
            prob_threshold,
            margin_threshold,
            bloom_k,
            bloom,
            hash_weights,
            payload,
        })
    }

    pub fn score_features(&self, features: &[f32; NUM_DENSE]) -> f32 {
        match self.model_kind {
            MODEL_KIND_LINEAR => self.score_linear(features),
            MODEL_KIND_MLP12 => self.score_mlp12(features),
            MODEL_KIND_GBDT => self.score_gbdt(features),
            _ => f32::NEG_INFINITY,
        }
    }

    fn score_linear(&self, features: &[f32; NUM_DENSE]) -> f32 {
        let mut s = self.base_score;
        for i in 0..NUM_DENSE {
            let w = read_f32(self.payload, i * 4);
            s += w * features[i];
        }
        s + read_f32(self.payload, NUM_DENSE * 4)
    }

    fn score_mlp12(&self, features: &[f32; NUM_DENSE]) -> f32 {
        let w1_bytes = MLP_HIDDEN * NUM_DENSE * 4;
        let b1_off = w1_bytes;
        let w2_off = b1_off + MLP_HIDDEN * 4;
        let b2_off = w2_off + MLP_HIDDEN * 4;
        let mut out = self.base_score + read_f32(self.payload, b2_off);
        for h in 0..MLP_HIDDEN {
            let mut z = read_f32(self.payload, b1_off + h * 4);
            let row = h * NUM_DENSE;
            for i in 0..NUM_DENSE {
                z += read_f32(self.payload, (row + i) * 4) * features[i];
            }
            let act = if z > 0.0 { z } else { 0.0 };
            out += act * read_f32(self.payload, w2_off + h * 4);
        }
        out
    }

    fn score_gbdt(&self, features: &[f32; NUM_DENSE]) -> f32 {
        let internal = (1usize << self.max_depth) - 1;
        let leaves = 1usize << self.max_depth;
        let tree_stride = internal * 6 + leaves * 4;
        let mut s = self.base_score;
        for t in 0..(self.num_trees as usize) {
            let base = t * tree_stride;
            let mut node = 0usize;
            for _ in 0..self.max_depth {
                let noff = base + node * 6;
                let feat = self.payload[noff] as usize;
                let thr = read_f32(self.payload, noff + 2);
                let val = if feat < NUM_DENSE { features[feat] } else { 0.0 };
                node = if val <= thr {
                    node * 2 + 1
                } else {
                    node * 2 + 2
                };
            }
            let leaf_idx = node - internal;
            s += read_f32(self.payload, base + internal * 6 + leaf_idx * 4);
        }
        s
    }
}
