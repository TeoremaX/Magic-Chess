#pragma once
#include <stdint.h>
// Gray-code decoder, usable from a GPIO ISR. Reversals/bounce subtract;
// an impossible two-bit transition discards the partial step.
struct EncoderDecoder {
  uint8_t last=3;
  int8_t partial=0;
  uint8_t edgesPerClick=4;
  int8_t direction=1;
  uint32_t edges=0, illegal=0, clicks=0;
  __attribute__((always_inline)) inline int8_t update(uint8_t ab) {
    ab &= 3;
    uint8_t old=last; last=ab;
    if (old==ab) return 0;
    ++edges;
    if ((old^ab)==3) { ++illegal; partial=0; return 0; }
    partial += (((old&1)^((ab>>1)&1)) ? 1 : -1);
    if (partial>=edgesPerClick) { partial=0; ++clicks; return direction; }
    if (partial<=-int(edgesPerClick)) { partial=0; ++clicks; return -direction; }
    return 0;
  }
};
