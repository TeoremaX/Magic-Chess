#include <Arduino.h>
#include <PDM.h>
// XIAO nRF52840 Sense, use a core supporting its onboard PDM microphone.
constexpr size_t N=24000;
int16_t recording[N];
volatile size_t captured=0;
volatile bool recordingNow=false;
void onAudio(){
  int16_t block[256];
  while(PDM.available()>0){
    int n=PDM.read(block,min((int)sizeof(block),PDM.available()))/2;
    if(n<=0)break;
    if(recordingNow){
      for(int i=0;i<n && captured<N;i++)recording[captured++]=block[i];
      if(captured>=N)recordingNow=false;
    }
  }
}
bool micOK=false;
void setup(){
  Serial.begin(115200);
  PDM.onReceive(onAudio);
  micOK=PDM.begin(1,16000);
  Serial.println(micOK?"PDM OK":"PDM ERROR");
}
void loop(){
  if(Serial.available() && Serial.read()=='r'){
    if(!micOK){Serial.println("PDM ERROR");return;}
    captured=0;recordingNow=true;unsigned long t=millis();
    while(recordingNow && millis()-t<4000)delay(1);
    recordingNow=false;
    if(captured!=N){Serial.println("PDM TIMEOUT");return;}
    Serial.println("MCWAV 48000");
    Serial.write((const uint8_t*)recording,sizeof(recording));
  }
  delay(2);
}
