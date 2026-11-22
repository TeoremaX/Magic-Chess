#include "sensor_matrix.h"
#include "config.h"

namespace {
bool stable[64] = {};
bool candidate[64] = {};
uint32_t changedAt[64] = {};
bool initialized = false;
bool dirty = false;
uint32_t lastRead = 0;

#if MAGIC_ENABLE_HALL
void readRaw(bool out[64]) {
  // 165 /PL low loads all parallel inputs; rising edge shifts from QH.
  digitalWrite(PIN_165_LOAD, LOW);
  delayMicroseconds(2); // Hardware pulse: not a long blocking wait.
  digitalWrite(PIN_165_LOAD, HIGH);
  for (int i = 0; i < 64; ++i) {
    bool level = digitalRead(PIN_165_DATA);
    const int sq = SENSOR_INDEX_TO_SQUARE[i];
    out[sq] = HALL_ACTIVE_LOW ? !level : level;
    digitalWrite(PIN_165_CLOCK, HIGH);
    delayMicroseconds(1);
    digitalWrite(PIN_165_CLOCK, LOW);
  }
}
#endif
}

namespace SensorMatrix {
void begin() {
#if MAGIC_ENABLE_HALL
  pinMode(PIN_165_LOAD, OUTPUT);
  pinMode(PIN_165_CLOCK, OUTPUT);
  pinMode(PIN_165_DATA, INPUT);
  digitalWrite(PIN_165_CLOCK, LOW);
  digitalWrite(PIN_165_LOAD, HIGH);
#endif
}
void poll(uint32_t now) {
#if MAGIC_ENABLE_HALL
  if (now - lastRead < SENSOR_SAMPLE_MS) return;
  lastRead = now;
  bool raw[64] = {};
  readRaw(raw);
  if (!initialized) {
    for (int i = 0; i < 64; ++i) {stable[i] = candidate[i] = raw[i]; changedAt[i] = now;}
    initialized = true; dirty = true;
    return;
  }
  for (int i = 0; i < 64; ++i) {
    if (raw[i] != candidate[i]) {candidate[i] = raw[i]; changedAt[i] = now;}
    if (candidate[i] != stable[i] && now - changedAt[i] >= SENSOR_DEBOUNCE_MS) {
      stable[i] = candidate[i]; dirty = true;
    }
  }
#else
  (void)now;
#endif
}
bool enabled() { return MAGIC_ENABLE_HALL != 0; }
bool hasSnapshot() { return initialized; }
bool consumeChanged() { bool result = dirty; dirty = false; return result; }
void snapshot(bool out[64]) { for (int i = 0; i < 64; ++i) out[i] = stable[i]; }
}
