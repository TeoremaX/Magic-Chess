#pragma once
#include "voice_model.h"
#if defined(VC_MODEL_VERSION) && VC_MODEL_VERSION == 2
#include "voice_cnn.h"
#else
#include "voice_features.h"
static_assert(VC_IN==vc::FEATURE_COUNT,"Model/feature mismatch");
inline void dense(const float* x,int in,float* y,int out,const int8_t* w,float scale,const float* b,bool relu){
  for(int j=0;j<out;j++){float sum=0;for(int i=0;i<in;i++)sum+=x[i]*w[i*out+j];float a=sum*scale+b[j];y[j]=relu&&a<0?0:a;}
}
inline int predict_voice(const int16_t* pcm,float& confidence){
  static float f[VC_IN],h1[VC_H1],h2[VC_H2],logits[VC_OUT];
  vc::features(pcm,f);
  for(int i=0;i<VC_IN;i++){float x=(f[i]-VC_MEAN[i])*VC_INV[i];f[i]=x<-5?-5:x>5?5:x;}
  dense(f,VC_IN,h1,VC_H1,VC_W1,VC_S1,VC_B1,true);
  dense(h1,VC_H1,h2,VC_H2,VC_W2,VC_S2,VC_B2,true);
  dense(h2,VC_H2,logits,VC_OUT,VC_W3,VC_S3,VC_B3,false);
  int best=0;for(int j=1;j<VC_OUT;j++)if(logits[j]>logits[best])best=j;
  float total=0;for(int j=0;j<VC_OUT;j++)total+=expf(logits[j]-logits[best]);
  confidence=1.0f/total;return best;
}
#endif
