#include <Arduino.h>
#include <PDM.h>
// XIAO nRF52840 Sense, use a core supporting its onboard PDM microphone.
constexpr size_t N=24000;
// The class micro_speech example and the working Sense diagnostic both
// read exactly one default PDM buffer in each notification.
int16_t audioBlock[DEFAULT_PDM_BUFFER_SIZE/sizeof(int16_t)];
int16_t recording[N];
volatile size_t captured=0;
volatile bool recordingNow=false;
volatile uint32_t samplesReceived=0;
volatile uint16_t lastPeak=0;
void onAudio(){
  const int bytes=PDM.read(audioBlock,sizeof(audioBlock));
  if(bytes<=0)return;
  const int n=bytes/sizeof(int16_t);
  uint16_t peak=0;
  for(int i=0;i<n;i++){int32_t v=audioBlock[i];unsigned a=v<0?-v:v;if(a>peak)peak=a;}
  lastPeak=peak;samplesReceived+=n;
  if(recordingNow){
    for(int i=0;i<n&&captured<N;i++)recording[captured++]=audioBlock[i];
    if(captured>=N)recordingNow=false;
  }
}
bool micOK=false;
unsigned long lastStatus=0;
void status(){
  if(!Serial)return;
  Serial.print(micOK?"PDM OK":"PDM ERROR");
  Serial.print(" | muestras=");Serial.print((unsigned long)samplesReceived);
  Serial.print(" | pico=");Serial.print(lastPeak);Serial.println(" | formato=MCWAV");
}
void setup(){
  Serial.begin(115200);
  pinMode(LED_BUILTIN,OUTPUT);
  // Same ten-second settling interval as the working hardware diagnostic.
  // Never wait for Serial: this also boots while powered without USB data.
  for(int i=0;i<10;i++){
    digitalWrite(LED_BUILTIN,LOW);
    if(Serial)Serial.println("NRF52840 OK | preparando PDM");
    delay(500);digitalWrite(LED_BUILTIN,HIGH);delay(500);
  }
  if(Serial)Serial.println("Iniciando PDM...");
  PDM.onReceive(onAudio);
  micOK=PDM.begin(1,16000);
  if(micOK)PDM.setGain(13);
  digitalWrite(LED_BUILTIN,micOK?HIGH:LOW);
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
  if(millis()-lastStatus>=1500){
    lastStatus=millis();status();
    if(micOK && samplesReceived)digitalWrite(LED_BUILTIN,!digitalRead(LED_BUILTIN));
  }
  delay(2);
}
