#include "../firmware/voice_tinyml/voice_window.h"
#include <cassert>
#include <vector>
int main(){
  std::vector<int16_t> audio(48000,0);
  // A late word previously cut off by a 1.5 s fixed capture.
  for(int i=27000;i<42000;++i)audio[i]=i%2?10000:-10000;
  size_t start=voiceWindow(audio.data(),audio.size(),24000);
  assert(start<=27000 && start+24000>=42000);
  assert(start>0);
  assert(voiceWindow(audio.data(),24000,24000)==0);
  std::vector<int16_t> quiet(48000,0);assert(voiceWindow(quiet.data(),48000,24000)==0);
  std::vector<int16_t> clip(48000,-32768);assert(voiceWindow(clip.data(),48000,24000)==0);
}
