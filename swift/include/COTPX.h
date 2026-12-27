#pragma once
#include <stdint.h>
#include <stddef.h>

typedef struct {
    uint8_t code[12];
    uint8_t code_len;
    uint8_t abstained;
    uint16_t candidate_count;
    float s1;
    float s2;
    float margin;
    float prob;
} OtpxResult;

size_t otpx_workspace_size(void);
size_t otpx_workspace_alignment(void);
void otpx_workspace_init(void *);
const uint8_t *otpx_model_data(void);
size_t otpx_model_size(void);
int32_t otpx_extract(void *, const uint8_t *, size_t, const uint8_t *, size_t,
                     const uint8_t *, size_t, const uint8_t *, size_t, uint8_t, uint8_t, OtpxResult *);
int32_t otpx_get_candidate(const void *, size_t, uint8_t *, float *);
