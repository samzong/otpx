#[inline]
pub fn fnv1a_32_init() -> u32 {
    0x811c_9dc5
}

#[inline]
pub fn fnv1a_32_byte(h: u32, b: u8) -> u32 {
    (h ^ (b as u32)).wrapping_mul(0x0100_0193)
}

#[inline]
pub fn fnv1a_32_u32(mut h: u32, v: u32) -> u32 {
    h = fnv1a_32_byte(h, (v & 0xff) as u8);
    h = fnv1a_32_byte(h, ((v >> 8) & 0xff) as u8);
    h = fnv1a_32_byte(h, ((v >> 16) & 0xff) as u8);
    fnv1a_32_byte(h, ((v >> 24) & 0xff) as u8)
}

#[inline]
pub fn fnv1a_64(bytes: &[u8]) -> u64 {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for &b in bytes {
        h = (h ^ (b as u64)).wrapping_mul(0x0100_0000_01b3);
    }
    h
}

pub fn contains_lower(bloom: &[u8], k: u16, word_bytes: &[u8]) -> bool {
    if bloom.is_empty() || k == 0 {
        return false;
    }
    let m = (bloom.len() as u64) * 8;
    let h = fnv1a_64(word_bytes);
    let h1 = (h & 0xffff_ffff) as u64;
    let h2 = ((h >> 32) | 1) as u64;
    for i in 0..(k as u64) {
        let bit = h1.wrapping_add(i.wrapping_mul(h2)) % m;
        let byte_idx = (bit >> 3) as usize;
        let bit_mask = 1u8 << (bit & 7);
        if (bloom[byte_idx] & bit_mask) == 0 {
            return false;
        }
    }
    true
}
