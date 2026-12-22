#include "../firmware/voice_tinyml/voice_window.h"
#include <cassert>
#include <vector>
#include <algorithm>
#include <random>

void verifyStreaming(const std::vector<int16_t>& audio){
  StreamingVoiceWindow<24000,256> detector;
  assert(sizeof(detector)<97000); // previous 96 KB buffer plus one callback
  size_t offset=0;
  while(offset<audio.size()){
    auto n=std::min<size_t>(1+(offset%733),audio.size()-offset);
    detector.add(audio.data()+offset,n);offset+=n;
  }
  const size_t expected=voiceWindow(audio.data(),audio.size(),24000);
  assert(detector.start()==expected);
  assert(std::equal(detector.data(),detector.data()+24000,audio.begin()+expected));
  detector.reset();assert(detector.data()==nullptr);
  detector.add(audio.data(),24000);assert(detector.start()==0);
  assert(std::equal(detector.data(),detector.data()+24000,audio.begin()));
}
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
  verifyStreaming(audio);verifyStreaming(quiet);verifyStreaming(clip);
  std::vector<int16_t> late(64000,0);
  for(size_t i=49000;i<63500;++i)late[i]=i%2?10000:-10000;
  verifyStreaming(late);
  auto lateStart=voiceWindow(late.data(),late.size(),24000);
  assert(lateStart>24000 && lateStart+24000>=63500);
  std::mt19937 rng(123);
  for(int test=0;test<12;++test){
    std::vector<int16_t> x(64000);
    for(auto& v:x)v=(int16_t)(rng()%65536-32768);
    verifyStreaming(x);
  }
}
