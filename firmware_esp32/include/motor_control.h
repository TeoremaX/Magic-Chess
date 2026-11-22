#pragma once
#include <Arduino.h>
#include <ArduinoJson.h>

namespace MotorControl {
void begin();
void poll(uint32_t now, bool mqttConnected);
bool enabled();
bool homed();
bool busy();
bool start(JsonObjectConst command, String &problem);
void abort(const char *why);
bool takeResult(String &id, bool &ok, String &detail);
}
