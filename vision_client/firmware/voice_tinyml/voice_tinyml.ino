#include <Arduino.h>
#include <PDM.h>
#include <ArduinoBLE.h>
#include <cmath>
#include <cstring>
// With Seeed nRF52 mbed-enabled Boards. No serial connection is required.
// Before training, this same sketch runs as a genuine microphone/ BLE diagnostic.
#if __has_include("voice_model.h")
  #include "voice_inference.h"
  #define MC_MODEL 1
#else
  #define MC_MODEL 0
#endif
#ifndef VC_PDM_GAIN
  #define VC_PDM_GAIN 13 // old models or microphone-only diagnostic
#endif
static_assert(VC_PDM_GAIN>=0 && VC_PDM_GAIN<=80,"PDM gain outside range");
constexpr size_t N=24000;
int16_t audioBlock[DEFAULT_PDM_BUFFER_SIZE/sizeof(int16_t)];
const char* labels[]={"alfa","bravo","charlie","delta","eco","foxtrot","golf","hotel",
                      "uno","dos","tres","cuatro","cinco","seis","siete","ocho",
                      "confirmar","cancelar","ruido","desconocido"};
BLEService voiceService("b8070200-9f4d-45cd-a24c-9a58b99b1100");
BLECharacteristic commandChar("b8070201-9f4d-45cd-a24c-9a58b99b1100",BLEWrite,5);
BLECharacteristic resultChar("b8070202-9f4d-45cd-a24c-9a58b99b1100",BLERead|BLENotify,19);
int16_t recording[N];
volatile size_t captured=0;
volatile bool recordingNow=false;
volatile uint32_t samplesReceived=0;
bool micOK=false,bleOK=false,wasConnected=false,requestActive=false,fromBLE=false;
uint32_t currentId=0,started=0,lastStatus=0;
void onAudio(){
  const int bytes=PDM.read(audioBlock,sizeof(audioBlock));
  if(bytes<=0)return;
  const int n=bytes/sizeof(int16_t);
  samplesReceived+=n;
  if(recordingNow){
    for(int i=0;i<n&&captured<N;i++)recording[captured++]=audioBlock[i];
    if(captured>=N)recordingNow=false;
  }
}
void put16(uint8_t* p,uint16_t v){p[0]=v&255;p[1]=v>>8;}
void put32(uint8_t* p,uint32_t v){for(int i=0;i<4;i++)p[i]=(v>>(8*i))&255;}
uint32_t get32(const uint8_t* p){return uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16)|(uint32_t(p[3])<<24);}
void report(uint8_t kind,uint32_t id,uint8_t code=255,uint16_t conf=0,uint16_t ms=0,uint16_t rms=0,uint16_t peak=0,uint16_t n=0,bool sendBLE=true){
  // V, version, kind, flags, request ID, label/error, confidence per mille, ms, RMS, peak, samples.
  uint8_t b[19]={'V',1,kind,uint8_t((micOK?1:0)|(MC_MODEL?2:0)),0,0,0,0,code};
  put32(b+4,id);put16(b+9,conf);put16(b+11,ms);put16(b+13,rms);put16(b+15,peak);put16(b+17,n);
  if(sendBLE && bleOK)resultChar.writeValue(b,sizeof(b));
}
void status(bool radio=false,uint32_t id=0){
  if(Serial){
    Serial.print(micOK?"PDM OK":"PDM ERROR");Serial.print(" | muestras=");Serial.print((unsigned long)samplesReceived);
    Serial.print(" | ganancia=");Serial.print(VC_PDM_GAIN);
    Serial.print(" | BLE=");Serial.print(bleOK?"OK":"ERROR");Serial.print(" | modelo=");Serial.println(MC_MODEL?"OK":"sin entrenar");
  }
  if(radio)report(0,id);
}
void startCapture(bool radio,uint32_t id){
  if(!micOK || requestActive){
    if(radio)report(3,id,micOK?3:1);
    else if(Serial)Serial.println(micOK?"PDM BUSY":"PDM ERROR");
    return;
  }
  currentId=id;fromBLE=radio;captured=0;started=millis();requestActive=true;recordingNow=true;
}
void finishCapture(){
  uint32_t id=currentId;bool radio=fromBLE;requestActive=false;recordingNow=false;
  if(captured!=N){
    if(radio)report(3,id,2,0,0,0,0,captured);
    else if(Serial)Serial.println("PDM TIMEOUT");
    return;
  }
  double sum=0;uint16_t peak=0;
  for(size_t i=0;i<N;i++){int32_t v=recording[i];unsigned a=v<0?-v:v;if(a>peak)peak=a;sum+=double(v)*v;}
  uint16_t rms=(uint16_t)sqrt(sum/N);
#if MC_MODEL
  unsigned long begin=millis();float confidence=0;int idx=predict_voice(recording,confidence);
  const char* label=confidence>=VC_MIN_CONFIDENCE?VC_LABELS[idx]:"desconocido";
  uint8_t code=19;for(uint8_t i=0;i<20;i++)if(strcmp(labels[i],label)==0){code=i;break;}
  uint16_t ms=(uint16_t)min((unsigned long)65535,millis()-begin);
  if(radio && BLE.connected())report(2,id,code,(uint16_t)(confidence*1000+.5f),ms,rms,peak,N);
  if(Serial){Serial.print("VOICE|");Serial.print(label);Serial.print("|");Serial.print(confidence,3);Serial.print("|");Serial.println(ms);}
#else
  if(radio && BLE.connected())report(1,id,255,0,0,rms,peak,N);
  if(Serial){Serial.print("PDM LEVEL | muestras=24000 | RMS=");Serial.print(rms);Serial.print(" | pico=");Serial.println(peak);}
#endif
}
void setup(){
  Serial.begin(115200); // Never while(!Serial): the battery has no USB data connection.
  pinMode(LED_BUILTIN,OUTPUT);
  // Preserve the known-working Sense PDM startup and gain before starting BLE.
  for(int i=0;i<10;i++){
    digitalWrite(LED_BUILTIN,LOW);
    if(Serial)Serial.println("NRF52840 OK | preparando PDM");
    delay(500);digitalWrite(LED_BUILTIN,HIGH);delay(500);
  }
  if(Serial)Serial.println("Iniciando PDM...");
  PDM.onReceive(onAudio);micOK=PDM.begin(1,16000);
  if(micOK)PDM.setGain(VC_PDM_GAIN);
  bleOK=BLE.begin();
  if(bleOK){
    BLE.setLocalName("MCVoice");BLE.setAdvertisedService(voiceService);
    voiceService.addCharacteristic(commandChar);voiceService.addCharacteristic(resultChar);
    BLE.addService(voiceService);
  }
  if(bleOK){report(0,0);BLE.advertise();}
  digitalWrite(LED_BUILTIN,micOK&&bleOK?HIGH:LOW);
  status();
}
void loop(){
  if(bleOK){
    BLE.poll();bool connected=BLE.connected();
    if(wasConnected && !connected){
      if(requestActive && fromBLE){recordingNow=false;requestActive=false;}
      BLE.advertise();
    }
    wasConnected=connected;
    if(connected && commandChar.written() && commandChar.valueLength()==5){
      uint8_t b[5];commandChar.readValue(b,5);uint32_t id=get32(b+1);
      if(id && b[0]=='s')status(true,id);
      else if(id && b[0]=='r')startCapture(true,id);
    }
  }
  if(Serial.available()){
    char c=Serial.read();
    if(c=='s'||c=='S')status();
    else if(c=='r'&&!requestActive)startCapture(false,0);
  }
  if(requestActive && (!recordingNow || millis()-started>=4000))finishCapture();
  if(!requestActive && millis()-lastStatus>=1500){
    lastStatus=millis();status();
    if(micOK && samplesReceived && bleOK)digitalWrite(LED_BUILTIN,!digitalRead(LED_BUILTIN));
  }
  delay(2);
}
