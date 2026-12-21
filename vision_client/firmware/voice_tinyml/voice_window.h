#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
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


// Exact streaming equivalent of voiceWindow(): one rolling window and one best
// window. The additional Block samples retain the start of a winning window
// even when it ends early in a PDM callback. Copy at most once per callback.
template<size_t Window, size_t Block> class StreamingVoiceWindow {
  static_assert(Window > 0 && Block > 0, "Invalid window");
  static constexpr size_t Capacity = Window + Block;
  int16_t ring[Capacity], best[Window];
  size_t total=0, bestEnd=0;
  uint64_t energy=0, bestEnergy=0;
  static uint64_t square(int16_t x){int32_t v=x;return uint64_t(v*v);}
 public:
  void reset(){total=bestEnd=0;energy=bestEnergy=0;}
  void add(const int16_t* input,size_t n){
    // Split arbitrary chunks so the winning window remains in the ring.
    while(n){
      size_t count=n>Block?Block:n; n-=count;
      bool changed=false;
      for(size_t i=0;i<count;++i){
        if(total>=Window)energy-=square(ring[(total-Window)%Capacity]);
        int16_t v=*input++;
        ring[total%Capacity]=v;energy+=square(v);++total;
        if(total>=Window&&(!bestEnd||energy>bestEnergy)){
          bestEnergy=energy;bestEnd=total;changed=true;
        }
      }
      if(changed){
        size_t start=(bestEnd-Window)%Capacity;
        size_t first=Capacity-start;
        if(first>Window)first=Window;
        memcpy(best,ring+start,first*sizeof(int16_t));
        if(first<Window)memcpy(best+first,ring,(Window-first)*sizeof(int16_t));
      }
    }
  }
  size_t start() const{return bestEnd?bestEnd-Window:0;}
  const int16_t* data() const{return bestEnd?best:nullptr;}
};
