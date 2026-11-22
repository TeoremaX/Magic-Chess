#pragma once
#include <Arduino.h>

namespace SensorMatrix {
void begin();
void poll(uint32_t now);
bool enabled();
bool hasSnapshot();
bool consumeChanged();
void snapshot(bool occupied[64]);
}
