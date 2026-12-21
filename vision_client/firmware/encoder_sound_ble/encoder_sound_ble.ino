#include <Arduino.h>
#include <esp_system.h>
#include <Preferences.h>
#include <NimBLEDevice.h> // NimBLE-Arduino 2.x
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <string.h>
#include "encoder_decoder.h"

// XIAO ESP32-C6, Arduino-ESP32 3.x, USB CDC on boot.
// Use the existing protected piezo connection. No voltage increase in software.
constexpr int PIN_A = D8, PIN_B = D9, PIN_SW = D10, BUZZ = D3;
constexpr uint16_t DEFAULT_BASE_HZ = 3000; // Change after SOUND|sweep, then upload again.
uint16_t baseHz = DEFAULT_BASE_HZ;
int rawSW, stableSW;
unsigned long changeAt = 0;
uint32_t boot, seq = 0, bleSendFailures = 0;
// GPIO A/B captured independently of BLE notifications and tone updates.
EncoderDecoder encoder;
portMUX_TYPE encoderMux=portMUX_INITIALIZER_UNLOCKED;
constexpr uint8_t QUEUE_SIZE=64;
volatile int8_t clickQueue[QUEUE_SIZE];
volatile uint8_t clickHead=0,clickTail=0;
volatile uint32_t dropped=0, edgesA=0, edgesB=0;
bool encTrace=false; unsigned long traceAt=0;
Preferences encPrefs; bool prefsOK=false;
void ARDUINO_ISR_ATTR encoderEdge(){
  portENTER_CRITICAL_ISR(&encoderMux);
  uint8_t ab=(digitalRead(PIN_A)<<1)|digitalRead(PIN_B);
  uint8_t change=encoder.last^ab; if(change&2)++edgesA; if(change&1)++edgesB;
  int8_t delta=encoder.update(ab);
  if(delta){
    uint8_t next=(clickHead+1)%QUEUE_SIZE;
    if(next==clickTail)++dropped;
    else {clickQueue[clickHead]=delta;clickHead=next;}
  }
  portEXIT_CRITICAL_ISR(&encoderMux);
}
int nextClick(){
  portENTER_CRITICAL(&encoderMux);
  int d=0;
  if(clickTail!=clickHead){d=clickQueue[clickTail];clickTail=(clickTail+1)%QUEUE_SIZE;}
  portEXIT_CRITICAL(&encoderMux);
  return d;
}
#ifdef LED_BUILTIN
constexpr int STATUS_LED=LED_BUILTIN;
#else
constexpr int STATUS_LED=-1;
#endif
// Seeed XIAO ESP32-C6 user LED. Optional; no external pin is used.
static_assert(STATUS_LED<0 || (STATUS_LED!=PIN_A && STATUS_LED!=PIN_B && STATUS_LED!=PIN_SW && STATUS_LED!=BUZZ), "LED pin conflicts");
constexpr bool LED_ACTIVE_LOW=true;
String ledState="idle";
unsigned long ledReceived=0;
void updateLED(bool connected){
  if(STATUS_LED<0)return;
  unsigned long t=millis();
  bool fresh=connected && (t-ledReceived<6500);
  bool on=!fresh ? (t%1600<120) : ledState=="ready" ? true :
    ledState=="error" ? (t%400<200) : ledState=="waiting" ? (t%1400<180) : false;
  digitalWrite(STATUS_LED, on==LED_ACTIVE_LOW?LOW:HIGH);
}
void encoderCommand(const String& s){
  bool setting=s=="ENC|2"||s=="ENC|4"||s=="ENC|reverse";
  if(s=="ENC|trace")encTrace=true;
  if(s=="ENC|quiet")encTrace=false;
  portENTER_CRITICAL(&encoderMux);
  if(setting){
    if(s=="ENC|reverse")encoder.direction=-encoder.direction;
    else encoder.edgesPerClick=(uint8_t)(s[4]-'0');
    encoder.partial=0;clickHead=clickTail=0;
  }
  uint32_t edges=encoder.edges,bad=encoder.illegal,clicks=encoder.clicks,lost=dropped,a=edgesA,b=edgesB;
  int threshold=encoder.edgesPerClick,dir=encoder.direction;
  portEXIT_CRITICAL(&encoderMux);
  if(s=="ENC|save" && prefsOK) {
    encPrefs.putUChar("edges",threshold); encPrefs.putChar("dir",dir);
    Serial.println("ENC configuracion guardada");
  }
  Serial.printf("ENC A=%d B=%d SW=%d edgesA=%lu edgesB=%lu edges=%lu invalid=%lu clicks=%lu lost=%lu threshold=%d direction=%d ble_fail=%lu\n",
       digitalRead(PIN_A),digitalRead(PIN_B),digitalRead(PIN_SW),(unsigned long)a,(unsigned long)b,(unsigned long)edges,(unsigned long)bad,(unsigned long)clicks,(unsigned long)lost,threshold,dir,(unsigned long)bleSendFailures);
}

struct Note { uint16_t value, ms; };
// Values are percentages of the selected resonant frequency, unless rawHz is true.
// Calibrated for the 3000 Hz resonance of the current buzzer.
// Distinct alerts use rhythm and small pitch changes, keeping most notes at resonance.
const Note ok[]     = {{96,100},{0,45},{100,180}};
const Note reject[] = {{100,230},{0,100},{94,230}};
const Note rival[]  = {{100,85},{0,65},{104,85},{0,65},{100,180}};
const Note check[]  = {{100,280},{0,115},{100,280}};
const Note mate[]   = {{94,145},{0,45},{100,145},{0,45},{106,145},{0,60},{100,420}};
const Note finish[] = {{104,130},{0,65},{100,360}};
const Note demo[]   = {{94,140},{0,70},{100,260},{0,70},{106,140},{0,70},{100,350}};
const Note sweep[]  = {
  {1000,550},{0,300},{1500,550},{0,300},{2000,550},{0,300},
  {2500,550},{0,300},{3000,550},{0,300},{3500,550},{0,300},
  {4000,550},{0,300},{4500,550},{0,300},{5000,550}
};
Note single[] = {{3000,650}};
const Note* notes = nullptr;
size_t count = 0, pos = 0;
unsigned long deadline = 0;
bool pwm = false, rawHz = false, verbose = false, overflow = false;
String line;

void silence() {
  notes = nullptr;
  if (pwm) ledcWriteTone(BUZZ, 0);
}

void toneStep() {
  if (!pwm || !notes || pos >= count) { silence(); return; }
  const Note& n = notes[pos++];
  uint32_t hz = rawHz ? n.value : uint32_t(baseHz) * n.value / 100;
  uint32_t actual = ledcWriteTone(BUZZ, hz);
  if (hz && verbose) Serial.printf("TEST %lu Hz (real %lu Hz)\n",
    (unsigned long)hz, (unsigned long)actual);
  if (hz && !actual) { Serial.println("ERROR PWM"); silence(); return; }
  deadline = millis() + n.ms;
}

template<size_t N> void play(const Note (&n)[N], bool raw = false, bool log = false) {
  if (!pwm) { Serial.println("ERROR PWM no inicializado"); return; }
  notes = n; count = N; pos = 0; rawHz = raw; verbose = log;
  toneStep();
}

bool readHz(const String& arg, uint16_t &hz) {
  if (!arg.length()) return false;
  for (size_t i=0; i<arg.length(); i++)
    if (arg[i] < '0' || arg[i] > '9') return false;
  long value = arg.toInt();
  if (value < 1000 || value > 5000) return false;
  hz = (uint16_t)value; return true;
}

void sound(const String& s) {
  if(s.startsWith("ENC|")){encoderCommand(s);return;}
  if(s=="LED|ready"||s=="LED|waiting"||s=="LED|error"||s=="LED|idle"){
    ledState=s.substring(4);ledReceived=millis();return;
  }
  if      (s == "SOUND|stats") {Serial.printf("SOUND PWM=%s pin=%d base=%u Hz\n",pwm?"OK":"ERROR",BUZZ,(unsigned)baseHz);return;}
  else if (s == "SOUND|ok")     play(ok);
  else if (s == "SOUND|reject") play(reject);
  else if (s == "SOUND|rival")  play(rival);
  else if (s == "SOUND|check")  play(check);
  else if (s == "SOUND|mate")   play(mate);
  else if (s == "SOUND|finish") play(finish);
  else if (s == "SOUND|demo")   play(demo, false, true);
  else if (s == "SOUND|sweep")  play(sweep, true, true);
  else if (s == "SOUND|stop")   silence();
  else if (s.startsWith("SOUND|freq|")) {
    uint16_t hz;
    if (readHz(s.substring(11), hz)) { single[0].value = hz; play(single, true, true); }
    else Serial.println("Usa 1000 a 5000 Hz");
  } else if (s.startsWith("SOUND|tune|")) {
    uint16_t hz;
    if (readHz(s.substring(11), hz)) {
      baseHz = hz; Serial.printf("BASE %u Hz (hasta reiniciar)\n", (unsigned)baseHz);
      play(demo);
    } else Serial.println("Usa 1000 a 5000 Hz");
  }
}

// A single 12-byte notification: MC, type, signed delta, boot ID, sequence.
static const char* SERVICE_UUID="b8070100-9f4d-45cd-a24c-9a58b99b1100";
static const char* RX_UUID="b8070101-9f4d-45cd-a24c-9a58b99b1100";
static const char* TX_UUID="b8070102-9f4d-45cd-a24c-9a58b99b1100";
struct SoundMessage { char text[65]; };
QueueHandle_t soundQueue=nullptr;
NimBLEServer* bleServer=nullptr;
NimBLECharacteristic* tx=nullptr;
class SoundCallbacks: public NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic* ch, NimBLEConnInfo& info) override {
    auto value=ch->getValue();
    if(!soundQueue || value.size()==0 || value.size()>64)return;
    SoundMessage msg={};
    memcpy(msg.text,value.data(),value.size());
    xQueueSend(soundQueue,&msg,0);
  }
};
void setupBLE(){
  soundQueue=xQueueCreate(8,sizeof(SoundMessage));
  NimBLEDevice::init("MagicChessEncoder");
  bleServer=NimBLEDevice::createServer();
  bleServer->advertiseOnDisconnect(true);
  auto svc=bleServer->createService(SERVICE_UUID);
  auto rx=svc->createCharacteristic(RX_UUID,NIMBLE_PROPERTY::WRITE,64);
  rx->setCallbacks(new SoundCallbacks());
  tx=svc->createCharacteristic(TX_UUID,NIMBLE_PROPERTY::NOTIFY,12);
  svc->start();
  auto adv=NimBLEDevice::getAdvertising();
  adv->addServiceUUID(SERVICE_UUID);
  adv->setName("MagicChessEncoder");
  adv->enableScanResponse(true);
  adv->start();
}
void sendEvent(const char* type, int delta = 0) {
  if (++seq==0)++seq;
  const uint32_t id=seq;
  if(tx && bleServer && bleServer->getConnectedCount()){
    uint8_t data[12]={'M','C',(uint8_t)(strcmp(type,"confirm")==0?1:2),(uint8_t)(int8_t)delta};
    for(int i=0;i<4;i++){data[4+i]=(uint8_t)(boot>>(8*i));data[8+i]=(uint8_t)(id>>(8*i));}
    if(!tx->notify(data,sizeof(data)))++bleSendFailures; // no retry of old physical presses
  }
  // USB diagnostics are independent of the live BLE transmission.
  if(Serial)Serial.printf("{\"event_type\":\"%s\",\"id\":\"%08lx-%lu\",\"delta\":%d}\n",
    type, (unsigned long)boot, (unsigned long)id, delta);
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_A, INPUT_PULLUP); pinMode(PIN_B, INPUT_PULLUP); pinMode(PIN_SW, INPUT_PULLUP);
  prefsOK=encPrefs.begin("mc_encoder",false);
  if(prefsOK){
    uint8_t n=encPrefs.getUChar("edges",4);encoder.edgesPerClick=n==2?2:4;
    encoder.direction=encPrefs.getChar("dir",1)<0?-1:1;
  }
  encoder.last=(digitalRead(PIN_A)<<1)|digitalRead(PIN_B);
  attachInterrupt(digitalPinToInterrupt(PIN_A),encoderEdge,CHANGE);
  attachInterrupt(digitalPinToInterrupt(PIN_B),encoderEdge,CHANGE);
  if(STATUS_LED>=0){pinMode(STATUS_LED,OUTPUT);digitalWrite(STATUS_LED,LED_ACTIVE_LOW?HIGH:LOW);}
  rawSW = stableSW = digitalRead(PIN_SW);
  boot = esp_random();
  pinMode(BUZZ, OUTPUT); digitalWrite(BUZZ, LOW);
  pwm = ledcAttach(BUZZ, DEFAULT_BASE_HZ, 8);
  if (pwm) ledcWriteTone(BUZZ, 0);
  Serial.println(pwm ? "MAGIC CHESS | encoder + buzzer listo" : "ERROR PWM");
  setupBLE();
}

void loop() {
  unsigned long now = millis();
  if(encTrace && now-traceAt>=500){traceAt=now;encoderCommand("ENC|diag");}
  // Drain a bounded number per loop; preserve physical event order.
  for(int i=0;i<4;i++){int d=nextClick();if(!d)break;sendEvent("rotate",d);}
  updateLED(bleServer && bleServer->getConnectedCount());
  int sw = digitalRead(PIN_SW);
  if (sw != rawSW) { rawSW = sw; changeAt = now; }
  if (rawSW != stableSW && now - changeAt >= 40) {
    stableSW = rawSW;
    if (stableSW == LOW) sendEvent("confirm");
  }
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      line.trim(); if (!overflow) sound(line);
      line = ""; overflow = false;
    } else if (!overflow) {
      if (line.length() < 64) line += c;
      else { line = ""; overflow = true; }
    }
  }
  SoundMessage msg;
  if(soundQueue && xQueueReceive(soundQueue,&msg,0)==pdTRUE){String cmd(msg.text);cmd.trim();sound(cmd);}
  if (notes && (int32_t)(millis() - deadline) >= 0) toneStep();
  delay(1);
}
