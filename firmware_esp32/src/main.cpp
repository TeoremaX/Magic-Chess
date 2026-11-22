#include <Arduino.h>
#include "config.h"
#include "sensor_matrix.h"
#include "motor_control.h"
#include "mqtt_manager.h"

namespace {
bool lastButton = HIGH;
uint32_t lastButtonChange = 0;
}
void setup() {
  Serial.begin(115200);
  SensorMatrix::begin();
  MotorControl::begin();
  MQTTManager::begin();
  if (PIN_CONFIRM_BUTTON >= 0) pinMode(PIN_CONFIRM_BUTTON, INPUT_PULLUP);
  Serial.printf("Magic Chess %s: sensors=%d motors=%d (no hardware motion unless enabled)\n",
                BOARD_ID, SensorMatrix::enabled(), MotorControl::enabled());
}
void loop() {
  const uint32_t now = millis();
  SensorMatrix::poll(now);
  MQTTManager::poll(now);
  if (PIN_CONFIRM_BUTTON >= 0) {
    bool pressed = digitalRead(PIN_CONFIRM_BUTTON) == LOW;
    if (pressed && lastButton == HIGH && now - lastButtonChange >= CONFIRM_DEBOUNCE_MS) {
      MQTTManager::publishConfirmation();
      lastButtonChange = now;
    }
    lastButton = pressed ? LOW : HIGH;
  }
  // No delay(): sensors, steppers and MQTT are serviced continuously.
}
