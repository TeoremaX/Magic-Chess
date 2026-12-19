#pragma once
#include <cmath>
#include <cstdint>
#include <cstddef>
namespace vc {
constexpr int N=24000,RATE=16000,FFT=512,FRAMES=48,MELS=24,HOP=(N-FFT)/(FRAMES-1),POOL=3,FEATURE_COUNT=(FRAMES/POOL)*MELS;
constexpr float VC_PI=3.14159265358979323846f;
inline void fft(float* r,float* im){
  for(int i=1,j=0;i<FFT;i++){int bit=FFT>>1;for(;j&bit;bit>>=1)j^=bit;j^=bit;if(i<j){float t=r[i];r[i]=r[j];r[j]=t;t=im[i];im[i]=im[j];im[j]=t;}}
  for(int len=2;len<=FFT;len<<=1){
    const float angle=-2*VC_PI/len,wr0=cosf(angle),wi0=sinf(angle);
    for(int i=0;i<FFT;i+=len){float wr=1,wi=0;
      for(int j=0;j<len/2;j++){
        int a=i+j,b=a+len/2;float tr=wr*r[b]-wi*im[b],ti=wr*im[b]+wi*r[b];
        float ar=r[a],ai=im[a];r[a]=ar+tr;im[a]=ai+ti;r[b]=ar-tr;im[b]=ai-ti;
        float next=wr*wr0-wi*wi0;wi=wr*wi0+wi*wr0;wr=next;
      }
    }
  }
}
inline void features(const int16_t* pcm,float* out){
  static float real[FFT],imag[FFT],window[FFT],power[FFT/2+1],edges[MELS+2];
  static bool init=false;
  if(!init){
    for(int i=0;i<FFT;i++)window[i]=.5f-.5f*cosf(2*VC_PI*i/(FFT-1));
    float low=2595*log10f(1+80.0f/700),high=2595*log10f(1+7600.0f/700);
    for(int m=0;m<MELS+2;m++)edges[m]=700*(powf(10,(low+(high-low)*m/(MELS+1))/2595)-1);
    init=true;
  }
  for(int i=0;i<FEATURE_COUNT;i++)out[i]=0;
  for(int frame=0;frame<FRAMES;frame++){
    float mean=0;const int16_t* p=pcm+frame*HOP;
    for(int i=0;i<FFT;i++)mean+=float(p[i])/32768.0f;
    mean/=FFT;
    for(int i=0;i<FFT;i++){real[i]=(float(p[i])/32768.0f-mean)*window[i];imag[i]=0;}
    fft(real,imag);
    for(int k=0;k<=FFT/2;k++)power[k]=(real[k]*real[k]+imag[k]*imag[k])/(FFT*FFT);
    for(int m=0;m<MELS;m++){
      float a=edges[m],b=edges[m+1],c=edges[m+2],sum=0;
      for(int k=0;k<=FFT/2;k++){
        float f=float(k)*RATE/FFT, l=(f-a)/(b-a),r=(c-f)/(c-b),w=l<r?l:r;
        if(w>0)sum+=power[k]*w;
      }
      out[(frame/POOL)*MELS+m]+=log10f(1e-8f+sum)/POOL;
    }
  }
}
}
