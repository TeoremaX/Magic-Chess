#pragma once
#include <Arduino.h>
namespace MQTTManager {
void begin();
void poll(uint32_t now);
bool connected();
void publishSnapshot();
void publishConfirmation();
}
