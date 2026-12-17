#include <Arduino.h>
#include <esp_system.h>
#include <NimBLEDevice.h> // NimBLE-Arduino 2.x
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include <string.h>

// XIAO ESP32-C6, Arduino-ESP32 3.x, USB CDC on boot.
// Use the existing protected piezo connection. No voltage increase in software.
constexpr int PIN_A = D8, PIN_B = D9, PIN_SW = D10, BUZZ = D3;
constexpr uint16_t DEFAULT_BASE_HZ = 3000; // Change after SOUND|sweep, then upload again.
uint16_t baseHz = DEFAULT_BASE_HZ;
int prevAB, steps = 0, rawSW, stableSW;
unsigned long changeAt = 0;
uint32_t boot, seq = 0;
const int8_t quadrature[16] = {0,-1,1,0,1,0,0,-1,-1,0,0,1,0,1,-1,0};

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
  if      (s == "SOUND|ok")     play(ok);
  else if (s == "SOUND|reject") play(reject);
  else if (s == "SOUND|rival")  play(rival);
  else if (s == "SOUND|check")  play(check);
  else if (s == "SOUND|mate")   play(mate);
  else if (s == "SOUND|finish") play(finish);
  else if (s == "SOUND|demo")   play(demo);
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
  const uint32_t id=++seq;
  Serial.printf("{\"event_type\":\"%s\",\"id\":\"%08lx-%lu\",\"delta\":%d}\n",
    type, (unsigned long)boot, (unsigned long)id, delta);
  if(!tx || !bleServer || !bleServer->getConnectedCount())return;
  uint8_t data[12]={'M','C',(uint8_t)(strcmp(type,"confirm")==0?1:2),(uint8_t)(int8_t)delta};
  for(int i=0;i<4;i++){data[4+i]=(uint8_t)(boot>>(8*i));data[8+i]=(uint8_t)(id>>(8*i));}
  tx->setValue(data,sizeof(data));
  tx->notify(); // No replay of a physical button press after a disconnect.
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_A, INPUT_PULLUP); pinMode(PIN_B, INPUT_PULLUP); pinMode(PIN_SW, INPUT_PULLUP);
  prevAB = (digitalRead(PIN_A) << 1) | digitalRead(PIN_B);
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
  int ab = (digitalRead(PIN_A) << 1) | digitalRead(PIN_B);
  if (ab != prevAB) {
    steps += quadrature[(prevAB << 2) | ab]; prevAB = ab;
    if (steps >= 4) { sendEvent("rotate", 1); steps = 0; }
    else if (steps <= -4) { sendEvent("rotate", -1); steps = 0; }
  }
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
