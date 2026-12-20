#pragma once
#include <stdint.h>
#include <stddef.h>
// Energy-based selection of a contiguous fixed-length input; no extra buffer,
// no inferred/padded speech, and no search over class probabilities.
inline size_t voiceWindow(const int16_t* pcm,size_t length,size_t window){
  if(length<=window||!window)return 0;
  auto sq=[](int16_t x)->uint64_t {int32_t v=x;return uint64_t(v*v);};
  uint64_t sum=0;for(size_t i=0;i<window;++i)sum+=sq(pcm[i]);
  uint64_t best=sum;size_t start=0;
  for(size_t i=window;i<length;++i){
    sum-=sq(pcm[i-window]);sum+=sq(pcm[i]);
    if(sum>best){best=sum;start=i-window+1;}
  }
  return start;
}
