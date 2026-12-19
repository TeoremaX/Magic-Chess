#pragma once
#include "voice_features_v2.h"
static_assert(VC_STEPS==vc2::STEPS && VC_MELS==vc2::MELS,"CNN/feature mismatch");
inline void cnn_conv_pool(const float* x,int steps,int in,float* y,int out,int width,
                          const int8_t* w,float scale,const float* b){
  for(int t=0;t<steps/2;t++)for(int j=0;j<out;j++){
    float pair=0;
    for(int u=0;u<2;u++){
      float sum=0;
      for(int k=0;k<width;k++){
        int i=t*2+u+k-width/2;if(i<0||i>=steps)continue;
        for(int c=0;c<in;c++)sum+=x[i*in+c]*w[(k*in+c)*out+j];
      }
      float z=sum*scale+b[j];pair+=z>0?z:0;
    }
    y[t*out+j]=pair*.5f;
  }
}
inline void cnn_dense(const float* x,int in,float* y,int out,const int8_t* w,float scale,const float* b,bool relu){
  for(int j=0;j<out;j++){
    float sum=0;for(int i=0;i<in;i++)sum+=x[i]*w[i*out+j];
    float z=sum*scale+b[j];y[j]=(relu&&z<0)?0:z;
  }
}
inline int predict_voice(const int16_t* pcm,float& confidence){
  static float f[VC_STEPS*VC_MELS],a[VC_STEPS/2*VC_C1],b[VC_STEPS/4*VC_C2],h[VC_H],logits[VC_OUT];
  vc2::features(pcm,f);
  for(int i=0;i<VC_STEPS*VC_MELS;i++){float z=(f[i]-VC_MEAN[i%VC_MELS])*VC_INV[i%VC_MELS];f[i]=z<-5?-5:z>5?5:z;}
  cnn_conv_pool(f,VC_STEPS,VC_MELS,a,VC_C1,5,VC_W1,VC_S1,VC_B1);
  cnn_conv_pool(a,VC_STEPS/2,VC_C1,b,VC_C2,3,VC_W2,VC_S2,VC_B2);
  cnn_dense(b,VC_STEPS/4*VC_C2,h,VC_H,VC_W3,VC_S3,VC_B3,true);
  cnn_dense(h,VC_H,logits,VC_OUT,VC_W4,VC_S4,VC_B4,false);
  int best=0;for(int i=1;i<VC_OUT;i++)if(logits[i]>logits[best])best=i;
  float total=0;for(int i=0;i<VC_OUT;i++)total+=expf(logits[i]-logits[best]);
  confidence=1.0f/total;return best;
}
