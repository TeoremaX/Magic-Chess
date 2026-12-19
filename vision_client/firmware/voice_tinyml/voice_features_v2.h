#pragma once
#include "voice_features.h"
namespace vc2 {
constexpr int STEPS=32, MELS=vc::MELS;
inline void features(const int16_t* pcm,float* out){
  static float real[vc::FFT],imag[vc::FFT],window[vc::FFT],power[vc::FFT/2+1],edges[MELS+2];
  static float mel[vc::FRAMES][MELS],energy[vc::FRAMES];
  static bool init=false;
  if(!init){
    for(int i=0;i<vc::FFT;i++)window[i]=.5f-.5f*cosf(2*vc::VC_PI*i/(vc::FFT-1));
    float low=2595*log10f(1+80.0f/700),high=2595*log10f(1+7600.0f/700);
    for(int m=0;m<MELS+2;m++)edges[m]=700*(powf(10,(low+(high-low)*m/(MELS+1))/2595)-1);
    init=true;
  }
  float peak=0,energyPeak=0;
  for(int frame=0;frame<vc::FRAMES;frame++){
    float mean=0;const int16_t* p=pcm+frame*vc::HOP;
    for(int i=0;i<vc::FFT;i++)mean+=float(p[i])/32768.0f;
    mean/=vc::FFT;
    for(int i=0;i<vc::FFT;i++){real[i]=(float(p[i])/32768.0f-mean)*window[i];imag[i]=0;}
    vc::fft(real,imag);
    for(int k=0;k<=vc::FFT/2;k++)power[k]=(real[k]*real[k]+imag[k]*imag[k])/(vc::FFT*vc::FFT);
    energy[frame]=0;
    for(int m=0;m<MELS;m++){
      float a=edges[m],b=edges[m+1],c=edges[m+2],sum=0;
      for(int k=0;k<=vc::FFT/2;k++){
        float f=float(k)*vc::RATE/vc::FFT,l=(f-a)/(b-a),r=(c-f)/(c-b),w=l<r?l:r;
        if(w>0)sum+=power[k]*w;
      }
      mel[frame][m]=sum;energy[frame]+=sum;if(sum>peak)peak=sum;
    }
    if(energy[frame]>energyPeak)energyPeak=energy[frame];
  }
  if(peak<1e-14f){for(int i=0;i<STEPS*MELS;i++)out[i]=0;return;}
  int first=0,last=vc::FRAMES-1;
  while(first<last && energy[first]<.035f*energyPeak)first++;
  while(last>first && energy[last]<.035f*energyPeak)last--;
  first=first>=2?first-2:0;last=last+2<vc::FRAMES?last+2:vc::FRAMES-1;
  if(last-first<8){first=(first+last)/2-4;if(first<0)first=0;if(first>vc::FRAMES-9)first=vc::FRAMES-9;last=first+8;}
  for(int t=0;t<vc::FRAMES;t++)for(int j=0;j<MELS;j++){
    float v=mel[t][j]/peak;mel[t][j]=(log10f(v>1e-6f?v:1e-6f)+6)/6;
  }
  for(int t=0;t<STEPS;t++){
    float pos=first+float(t)*(last-first)/(STEPS-1);int i=int(pos),j=i<vc::FRAMES-1?i+1:i;float a=pos-i;
    for(int k=0;k<MELS;k++)out[t*MELS+k]=mel[i][k]*(1-a)+mel[j][k]*a;
  }
}
}
