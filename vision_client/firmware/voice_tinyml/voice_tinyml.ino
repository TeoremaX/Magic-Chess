#include <Arduino.h>
#include <PDM.h>
#if !__has_include("voice_model.h")
#error "Primero entrena con edge_voice/train_voice.py para generar voice_model.h"
#endif
#include "voice_inference.h"
constexpr float MIN_CONFIDENCE=VC_MIN_CONFIDENCE; // Calibrated on validation, never test.
int16_t recording[vc::N];
volatile size_t captured=0;
volatile bool recordingNow=false;
bool micOK=false;
void onAudio(){
  int16_t block[256];
  while(PDM.available()>0){
    int n=PDM.read(block,min((int)sizeof(block),PDM.available()))/2;
    if(n<=0)break;
    if(recordingNow){
      for(int i=0;i<n&&captured<vc::N;i++)recording[captured++]=block[i];
      if(captured>=vc::N)recordingNow=false;
    }
  }
}
void setup(){
  Serial.begin(115200);PDM.onReceive(onAudio);micOK=PDM.begin(1,vc::RATE);
  Serial.println(micOK?"VOICE READY | enviar r + nueva linea":"PDM ERROR");
}
void loop(){
  if(Serial.available() && Serial.read()=='r'){
    if(!micOK){Serial.println("PDM ERROR");return;}
    captured=0;recordingNow=true;unsigned long start=millis();
    while(recordingNow && millis()-start<4000)delay(1);
    recordingNow=false;if(captured!=vc::N){Serial.println("PDM TIMEOUT");return;}
    unsigned long t=millis();float confidence=0;int idx=predict_voice(recording,confidence);
    const char* label=confidence>=MIN_CONFIDENCE?VC_LABELS[idx]:"desconocido";
    Serial.print("VOICE|");Serial.print(label);Serial.print("|");Serial.print(confidence,3);
    Serial.print("|");Serial.println(millis()-t);
  }
  delay(2);
}
