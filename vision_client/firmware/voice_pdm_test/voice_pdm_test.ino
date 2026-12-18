#include <Arduino.h>
#include <PDM.h>
// XIAO nRF52840 Sense, use a core supporting its onboard PDM microphone.
constexpr size_t N=24000;
int16_t recording[N];
volatile size_t captured=0;
volatile bool recordingNow=false;
volatile uint32_t samplesReceived=0;
volatile uint16_t lastPeak=0;
void onAudio(){
  int16_t block[256];
  while(PDM.available()>0){
    int n=PDM.read(block,min((int)sizeof(block),PDM.available()))/2;
    if(n<=0)break;
    uint16_t peak=0;
    for(int i=0;i<n;i++){int v=block[i];unsigned a=v<0?-v:v;if(a>peak)peak=a;}
    lastPeak=peak;samplesReceived+=n;
    if(recordingNow){
      for(int i=0;i<n && captured<N;i++)recording[captured++]=block[i];
      if(captured>=N)recordingNow=false;
    }
  }
}
bool micOK=false;
unsigned long lastStatus=0;
void status(){
  if(!Serial)return;
  Serial.print(micOK?"PDM OK":"PDM ERROR");
  Serial.print(" | muestras=");Serial.print((unsigned long)samplesReceived);
  Serial.print(" | pico=");Serial.println(lastPeak);
}
void setup(){
  Serial.begin(115200);
  PDM.onReceive(onAudio);
  micOK=PDM.begin(1,16000);
  status();
}
void loop(){
  if(Serial.available()){
    char c=Serial.read();
    if(c=='s'||c=='S'){status();return;}
    if(c!='r')return;
    if(!micOK){Serial.println("PDM ERROR");return;}
    captured=0;recordingNow=true;unsigned long t=millis();
    while(recordingNow && millis()-t<4000)delay(1);
    recordingNow=false;
    if(captured!=N){Serial.println("PDM TIMEOUT");return;}
    Serial.println("MCWAV 48000");
    Serial.write((const uint8_t*)recording,sizeof(recording));
  }
  if(Serial && millis()-lastStatus>=1500){lastStatus=millis();status();}
  delay(2);
}
