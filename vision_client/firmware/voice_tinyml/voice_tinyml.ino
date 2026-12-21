#include <Arduino.h>
#include <PDM.h>
// The non-mbed Seeed nRF52 core ships Bluefruit (Nordic SoftDevice).
// Select it by architecture, not by whether Arduino's library scan has
// already added bluefruit.h to the include path.
#if defined(ARDUINO_ARCH_NRF52) && !defined(ARDUINO_ARCH_MBED)
  #include <bluefruit.h>
  #include <Adafruit_TinyUSB.h>
  #include <FreeRTOS.h>
  #include <queue.h>
  #define MC_BLUEFRUIT 1
#else
  #include <ArduinoBLE.h>
  #define MC_BLUEFRUIT 0
#endif
#include <cmath>
#include <cstring>
#include "voice_window.h"
// Supports Seeed nRF52 (Bluefruit) and mbed (ArduinoBLE). USB is optional.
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
constexpr uint16_t GUIDED_MS=4000;
constexpr size_t N=24000, GUIDED_N=16*GUIDED_MS; // 1.5 s model; 4 s at 16 kHz
int16_t audioBlock[DEFAULT_PDM_BUFFER_SIZE/sizeof(int16_t)];
const char* labels[]={"alfa","bravo","charlie","delta","eco","foxtrot","golf","hotel",
                      "uno","dos","tres","cuatro","cinco","seis","siete","ocho",
                      "confirmar","cancelar","ruido","desconocido"};
BLEService voiceService("b8070200-9f4d-45cd-a24c-9a58b99b1100");
#if MC_BLUEFRUIT
BLECharacteristic commandChar("b8070201-9f4d-45cd-a24c-9a58b99b1100");
BLECharacteristic resultChar("b8070202-9f4d-45cd-a24c-9a58b99b1100");
struct RadioCommand { uint16_t conn; uint8_t bytes[5]; };
QueueHandle_t commandQueue=nullptr;
void onRadioWrite(uint16_t conn,BLECharacteristic*,uint8_t* data,uint16_t len){
  // Runs in the Bluefruit callback task: copy only; capture/inference in loop().
  if(len!=5 || !commandQueue)return;
  RadioCommand cmd;cmd.conn=conn;memcpy(cmd.bytes,data,5);
  xQueueSend(commandQueue,&cmd,0);
}
#else
BLECharacteristic commandChar("b8070201-9f4d-45cd-a24c-9a58b99b1100",BLEWrite,5);
BLECharacteristic resultChar("b8070202-9f4d-45cd-a24c-9a58b99b1100",BLERead|BLENotify,19);
#endif
StreamingVoiceWindow<N, sizeof(audioBlock)/sizeof(int16_t)> recording;
volatile size_t captureTarget=N;
volatile size_t captured=0;
volatile bool recordingNow=false;
volatile uint32_t samplesReceived=0;
bool micOK=false,bleOK=false,wasConnected=false,requestActive=false,fromBLE=false;
uint32_t currentId=0,started=0,lastStatus=0;
bool setupRadio(){
#if MC_BLUEFRUIT
  commandQueue=xQueueCreate(4,sizeof(RadioCommand));
  if(!commandQueue || !Bluefruit.begin(1,0))return false;
  Bluefruit.setName("MCVoice");
  if(voiceService.begin()!=0)return false;
  commandChar.setProperties(CHR_PROPS_WRITE);
  commandChar.setPermission(SECMODE_NO_ACCESS,SECMODE_OPEN);
  commandChar.setFixedLen(5);
  commandChar.setWriteCallback(onRadioWrite);
  if(commandChar.begin()!=0)return false;
  resultChar.setProperties(CHR_PROPS_READ|CHR_PROPS_NOTIFY);
  resultChar.setPermission(SECMODE_OPEN,SECMODE_NO_ACCESS);
  resultChar.setFixedLen(19);
  if(resultChar.begin()!=0)return false;
  Bluefruit.Advertising.addFlags(BLE_GAP_ADV_FLAGS_LE_ONLY_GENERAL_DISC_MODE);
  if(!Bluefruit.Advertising.addService(voiceService))return false;
  Bluefruit.ScanResponse.addName();
  Bluefruit.Advertising.restartOnDisconnect(true);
#else
  if(!BLE.begin())return false;
  BLE.setLocalName("MCVoice");BLE.setAdvertisedService(voiceService);
  voiceService.addCharacteristic(commandChar);voiceService.addCharacteristic(resultChar);
  BLE.addService(voiceService);
#endif
  return true;
}
bool radioAdvertise(){
#if MC_BLUEFRUIT
  return Bluefruit.Advertising.start(0);
#else
  return BLE.advertise();
#endif
}
bool radioConnected(){
  if(!bleOK)return false;
#if MC_BLUEFRUIT
  return Bluefruit.connected()!=0;
#else
  return BLE.connected();
#endif
}
void radioPublish(const uint8_t* data,size_t n){
#if MC_BLUEFRUIT
  resultChar.write(data,n);
  if(radioConnected() && resultChar.notifyEnabled())
    resultChar.notify(data,n);
#else
  resultChar.writeValue(data,n);
#endif
}
bool radioRead(uint8_t* data){
#if MC_BLUEFRUIT
  RadioCommand cmd;
  while(xQueueReceive(commandQueue,&cmd,0)==pdTRUE){
    if(Bluefruit.connected(cmd.conn)){memcpy(data,cmd.bytes,5);return true;}
  }
  return false;
#else
  return commandChar.written() && commandChar.valueLength()==5 && commandChar.readValue(data,5)==5;
#endif
}

void onAudio(){
  const int bytes=PDM.read(audioBlock,sizeof(audioBlock));
  if(bytes<=0)return;
  const int n=bytes/sizeof(int16_t);
  samplesReceived+=n;
  if(recordingNow){
    size_t count=min((size_t)n,(size_t)(captureTarget-captured));
    recording.add(audioBlock,count);captured+=count;
    if(captured>=captureTarget)recordingNow=false;
  }
}
void put16(uint8_t* p,uint16_t v){p[0]=v&255;p[1]=v>>8;}
void put32(uint8_t* p,uint32_t v){for(int i=0;i<4;i++)p[i]=(v>>(8*i))&255;}
uint32_t get32(const uint8_t* p){return uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16)|(uint32_t(p[3])<<24);}
void report(uint8_t kind,uint32_t id,uint8_t code=255,uint16_t conf=0,uint16_t ms=0,uint16_t rms=0,uint16_t peak=0,uint16_t n=0,bool sendBLE=true){
  // V, version, kind, flags, request ID, label/error, confidence per mille, ms, RMS, peak, samples.
  uint8_t b[19]={'V',1,kind,uint8_t((micOK?1:0)|(MC_MODEL?2:0)),0,0,0,0,code};
  put32(b+4,id);put16(b+9,conf);put16(b+11,ms);put16(b+13,rms);put16(b+15,peak);put16(b+17,n);
  if(sendBLE && bleOK)radioPublish(b,sizeof(b));
}
void status(bool radio=false,uint32_t id=0){
  if(Serial){
    Serial.print(micOK?"PDM OK":"PDM ERROR");Serial.print(" | muestras=");Serial.print((unsigned long)samplesReceived);
    Serial.print(" | ganancia=");Serial.print(VC_PDM_GAIN);
    Serial.print(" | BLE=");Serial.print(bleOK?"OK":"ERROR");Serial.print(" | modelo=");Serial.print(MC_MODEL?"OK":"sin entrenar");
    Serial.print(MC_BLUEFRUIT?" | stack=Bluefruit":" | stack=ArduinoBLE");
#if MC_MODEL
  #if defined(VC_MODEL_VERSION)
    Serial.print(" | v=");Serial.print(VC_MODEL_VERSION);
  #else
    Serial.print(" | v=1");
  #endif
    Serial.print(" | umbral=");Serial.print(VC_MIN_CONFIDENCE,2);
#endif
    Serial.println();
  }
  if(radio)report(0,id,1,0,GUIDED_MS); // guided capability and duration (older firmware sends 0)
}
void startCapture(bool radio,uint32_t id,bool guided=false){
  if(!micOK || requestActive){
    if(radio)report(3,id,micOK?3:1);
    else if(Serial)Serial.println(micOK?"PDM BUSY":"PDM ERROR");
    return;
  }
  currentId=id;fromBLE=radio;captured=0;recording.reset();captureTarget=guided?GUIDED_N:N;
  started=millis();requestActive=true;recordingNow=true;
  if(guided && radio)report(4,id,255,0,GUIDED_MS); // issued AFTER PDM buffer is armed
  if(guided && Serial){Serial.print("VOICE_START|");Serial.println(GUIDED_MS);}
}
void finishCapture(){
  uint32_t id=currentId;bool radio=fromBLE;requestActive=false;recordingNow=false;
  if(captured!=captureTarget){
    if(radio)report(3,id,2,0,0,0,0,(uint16_t)min((size_t)N,(size_t)captured));
    else if(Serial)Serial.println("PDM TIMEOUT");
    return;
  }
  const int16_t* input=recording.data();
  if(Serial) {Serial.print("VOICE_WINDOW_MS|");Serial.println((unsigned long)(recording.start()/16));}
  double sum=0;uint16_t peak=0;
  for(size_t i=0;i<N;i++){int32_t v=input[i];unsigned a=v<0?-v:v;if(a>peak)peak=a;sum+=double(v)*v;}
  uint16_t rms=(uint16_t)sqrt(sum/N);
#if MC_MODEL
  unsigned long begin=millis();float confidence=0;int idx=predict_voice(input,confidence);
  const char* label=confidence>=VC_MIN_CONFIDENCE?VC_LABELS[idx]:"desconocido";
  uint8_t code=19;for(uint8_t i=0;i<20;i++)if(strcmp(labels[i],label)==0){code=i;break;}
  uint16_t ms=(uint16_t)min((unsigned long)65535,millis()-begin);
  if(radio && radioConnected())report(2,id,code,(uint16_t)(confidence*1000+.5f),ms,rms,peak,N);
  if(Serial){
    // Report the argmax even when the calibrated threshold rejects it.
    Serial.print("VOICE_DIAG|");Serial.print(VC_LABELS[idx]);Serial.print("|");
    Serial.print(confidence,3);Serial.print("|rms=");Serial.print(rms);Serial.print("|peak=");Serial.println(peak);
    Serial.print("VOICE|");Serial.print(label);Serial.print("|");Serial.print(confidence,3);Serial.print("|");Serial.println(ms);
  }
#else
  if(radio && radioConnected())report(1,id,255,0,0,rms,peak,N);
  if(Serial){Serial.print("PDM LEVEL | muestras=24000 | RMS=");Serial.print(rms);Serial.print(" | pico=");Serial.println(peak);}
#endif
}
void setup(){
  Serial.begin(115200); // Never while(!Serial): the battery has no USB data connection.
  pinMode(LED_BUILTIN,OUTPUT);
  // Preserve the known-working Sense settling interval and microphone gain.
  for(int i=0;i<10;i++){
    digitalWrite(LED_BUILTIN,LOW);
    if(Serial)Serial.println("NRF52840 OK | preparando PDM");
    delay(500);digitalWrite(LED_BUILTIN,HIGH);delay(500);
  }
#if MC_BLUEFRUIT
  // PDM 1.1.13 checks whether SoftDevice is active when selecting its clock.
  // Initialize the radio first, then start PDM, before advertising.
  bleOK=setupRadio();
#endif
  if(Serial)Serial.println("Iniciando PDM...");
  PDM.onReceive(onAudio);micOK=PDM.begin(1,16000);
  if(micOK)PDM.setGain(VC_PDM_GAIN);
#if !MC_BLUEFRUIT
  bleOK=setupRadio();
#endif
  if(bleOK){report(0,0);bleOK=radioAdvertise();}
  digitalWrite(LED_BUILTIN,micOK&&bleOK?HIGH:LOW);
  status();
}
void loop(){
  if(bleOK){
#if !MC_BLUEFRUIT
    BLE.poll();
#endif
    bool connected=radioConnected();
    if(wasConnected && !connected){
      if(requestActive && fromBLE){recordingNow=false;requestActive=false;}
#if MC_BLUEFRUIT
      xQueueReset(commandQueue);
#else
      radioAdvertise();
#endif
    }
    wasConnected=connected;
    uint8_t b[5];
    if(connected && radioRead(b)){
      uint32_t id=get32(b+1);
      if(id && b[0]=='s')status(true,id);
      else if(id && (b[0]=='r'||b[0]=='g'))startCapture(true,id,b[0]=='g');
    }
  }
  if(Serial.available()){
    char c=Serial.read();
    if(c=='s'||c=='S')status();
    else if((c=='r'||c=='g')&&!requestActive)startCapture(false,0,c=='g');
  }
  if(requestActive && (!recordingNow || millis()-started>=GUIDED_MS+2000))finishCapture();
  if(!requestActive && millis()-lastStatus>=1500){
    lastStatus=millis();status();
    if(micOK && samplesReceived && bleOK)digitalWrite(LED_BUILTIN,!digitalRead(LED_BUILTIN));
  }
  delay(2);
}
