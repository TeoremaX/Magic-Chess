#pragma once
#include <Arduino.h>
// All hardware configuration goes here. Unverified hardware is OFF by default.
#if __has_include("secrets.h")
#include "secrets.h"
#else
#define MAGIC_WIFI_SSID ""
#define MAGIC_WIFI_PASSWORD ""
#define MAGIC_BROKER_HOST "127.0.0.1"
#define MAGIC_BROKER_PORT 1883
#define MAGIC_MQTT_USER ""
#define MAGIC_MQTT_PASSWORD ""
#endif

#ifndef MAGIC_BOARD_ID
#define MAGIC_BOARD_ID "board_01"
#endif
static constexpr char BOARD_ID[] = MAGIC_BOARD_ID;
#ifndef MAGIC_ENABLE_HALL
#define MAGIC_ENABLE_HALL 0
#endif
#ifndef MAGIC_ENABLE_MOTORS
#define MAGIC_ENABLE_MOTORS 0
#endif

// GPIO values MUST be selected for the EXACT ESP32 variant and wiring.
#ifdef MAGIC_BOARD_XIAO_C6
// Pines seguros sin funciones de boot-strapping en Seeed XIAO ESP32-C6 (D0=GPIO0, D1=GPIO1, D2=GPIO2)
static constexpr int PIN_165_LOAD = D0;
static constexpr int PIN_165_CLOCK = D1;
static constexpr int PIN_165_DATA = D2;
static constexpr int PIN_CONFIRM_BUTTON = -1;  // Confirmación desde pantalla circular nRF52840
#else
static constexpr int PIN_165_LOAD = -1;
static constexpr int PIN_165_CLOCK = -1;
static constexpr int PIN_165_DATA = -1;
static constexpr int PIN_CONFIRM_BUTTON = -1;  // optional; -1 = UI confirmation
#endif

static constexpr int PIN_X_STEP = -1;
static constexpr int PIN_X_DIR = -1;
static constexpr int PIN_X_ENABLE = -1;
static constexpr int PIN_Y_STEP = -1;
static constexpr int PIN_Y_DIR = -1;
static constexpr int PIN_Y_ENABLE = -1;
static constexpr int PIN_LIMIT_X = -1;
static constexpr int PIN_LIMIT_Y = -1;
static constexpr int PIN_SERVO = -1;

// For 8 SN74HC165N in serial, first shifted bit is logical a1 by DEFAULT.
// Verify with an individual magnet, then rewrite this permutation for wiring.
static constexpr uint8_t SENSOR_INDEX_TO_SQUARE[64] = {
  0, 1, 2, 3, 4, 5, 6, 7,
  8, 9,10,11,12,13,14,15,
 16,17,18,19,20,21,22,23,
 24,25,26,27,28,29,30,31,
 32,33,34,35,36,37,38,39,
 40,41,42,43,44,45,46,47,
 48,49,50,51,52,53,54,55,
 56,57,58,59,60,61,62,63
};
static constexpr bool HALL_ACTIVE_LOW = true;
static constexpr uint32_t SENSOR_SAMPLE_MS = 5;
static constexpr uint32_t SENSOR_DEBOUNCE_MS = 75;
static constexpr uint32_t SENSOR_REPORT_INTERVAL_MS = 5000;
static constexpr uint32_t CONFIRM_DEBOUNCE_MS = 80;

// NOT MEASURED: update only after homing, geometric and power validation.
static constexpr long ORIGIN_X_STEPS = 0;
static constexpr long ORIGIN_Y_STEPS = 0;
static constexpr long STEPS_PER_FILE = 200;
static constexpr long STEPS_PER_RANK = 200;
static constexpr long X_MIN_STEPS = 0;
static constexpr long Y_MIN_STEPS = 0;
static constexpr long X_MAX_STEPS = 1500;
static constexpr long Y_MAX_STEPS = 1500;
static constexpr float MOTOR_MAX_SPEED = 250.0f;
static constexpr float MOTOR_ACCELERATION = 120.0f;
static constexpr float HOMING_SPEED = 100.0f;
static constexpr uint32_t HOMING_TIMEOUT_MS = 25000;
static constexpr uint32_t SERVO_WAIT_MS = 350;
static constexpr int SERVO_PICK_DEG = 80;    // PLACEHOLDER: raise magnet, verify
static constexpr int SERVO_RELEASE_DEG = 10; // PLACEHOLDER: lower magnet, verify
static constexpr uint8_t MAX_WAYPOINTS = 90;

#if MAGIC_ENABLE_HALL
static_assert(PIN_165_LOAD >= 0 && PIN_165_CLOCK >= 0 && PIN_165_DATA >= 0,
              "Configure 165 GPIOs before enabling Hall sensors");
#endif
#if MAGIC_ENABLE_MOTORS
static_assert(PIN_X_STEP >= 0 && PIN_X_DIR >= 0 && PIN_X_ENABLE >= 0 &&
              PIN_Y_STEP >= 0 && PIN_Y_DIR >= 0 && PIN_Y_ENABLE >= 0 &&
              PIN_LIMIT_X >= 0 && PIN_LIMIT_Y >= 0 && PIN_SERVO >= 0,
              "Configure motor, endstop and servo GPIOs before enabling motors");
#endif
