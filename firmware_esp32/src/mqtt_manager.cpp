#include "mqtt_manager.h"
#include "config.h"
#include "sensor_matrix.h"
#include "motor_control.h"
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

namespace {
WiFiClient wifi;
PubSubClient mqtt(wifi);
uint32_t lastWifiAttempt = 0, lastMqttAttempt = 0, lastSensorReport = 0;
uint32_t sensorSequence = 0;
String bootId;
String baseTopic;
String lastCompleted[8];
uint8_t completedIndex = 0;

void status(const String &id, const char *state, const String &detail = "") {
  JsonDocument doc;
  doc["event_type"] = "motor_status";
  doc["command_id"] = id;
  doc["board_id"] = BOARD_ID;
  doc["state"] = state;
  doc["detail"] = detail;
  char payload[512]; size_t n = serializeJson(doc, payload, sizeof(payload));
  if (mqtt.connected() && n && n < sizeof(payload)) mqtt.publish((baseTopic + "/motor/status").c_str(), payload);
}
void callback(char* topic, byte* bytes, unsigned int length) {
  if (String(topic) != baseTopic + "/motor/command" || length >= 1800) return;
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, bytes, length);
  if (err || doc["event_type"] != "motor_command" || doc["board_id"] != BOARD_ID) return;
  JsonObjectConst cmd = doc.as<JsonObjectConst>();
  String id = String(cmd["command_id"] | "");
  if (id.length() == 0) return;
  for (const String &prev : lastCompleted) {
    if (prev == id) {status(id, "completed", "duplicate id; already completed");return;}
  }
  String problem;
  if (MotorControl::start(cmd, problem)) status(id, "accepted");
  else status(id, "rejected", problem);
}
}

namespace MQTTManager {
void begin() {
  baseTopic = String("magic/") + BOARD_ID;
  bootId = String((uint32_t)esp_random(), HEX);
  WiFi.mode(WIFI_STA);
  mqtt.setServer(MAGIC_BROKER_HOST, MAGIC_BROKER_PORT);
  mqtt.setBufferSize(2048);
  mqtt.setKeepAlive(25);
  mqtt.setCallback(callback);
}
bool connected() {return mqtt.connected();}
void publishSnapshot() {
  if (!mqtt.connected() || !SensorMatrix::hasSnapshot()) return;
  bool cells[64]; SensorMatrix::snapshot(cells);
  JsonDocument doc;
  doc["event_type"] = "occupancy";
  doc["board_id"] = BOARD_ID;
  doc["boot_id"] = bootId;
  doc["sequence"] = ++sensorSequence;
  JsonArray arr = doc["occupied"].to<JsonArray>();
  for (int i=0;i<64;i++) if (cells[i]) {
    char pos[3] = {char('a' + (i % 8)), char('1' + (i / 8)), 0};
    arr.add(String(pos));
  }
  char payload[1250]; size_t n = serializeJson(doc, payload, sizeof(payload));
  if (n && n < sizeof(payload)) mqtt.publish((baseTopic + "/sensors").c_str(), payload, false);
}
void publishConfirmation() {
  if (!mqtt.connected()) return;
  JsonDocument doc;
  doc["event_type"]="confirm";doc["board_id"]=BOARD_ID;
  char out[160];serializeJson(doc,out,sizeof(out));
  mqtt.publish((baseTopic+"/button").c_str(),out);
}
void poll(uint32_t now) {
  if (WiFi.status() != WL_CONNECTED) {
    if (now - lastWifiAttempt >= 5000) {
      lastWifiAttempt = now;
      if (strlen(MAGIC_WIFI_SSID)) WiFi.begin(MAGIC_WIFI_SSID, MAGIC_WIFI_PASSWORD);
    }
    MotorControl::poll(now, false);
    return;
  }
  // A blocking TCP reconnect must NEVER starve an active AccelStepper transfer.
  if (!mqtt.connected() && MotorControl::busy()) MotorControl::abort("MQTT disconnected");
  if (!mqtt.connected() && now - lastMqttAttempt >= 3000) {
    lastMqttAttempt = now;
    String name = String("magic-") + BOARD_ID;
    // Retained LWT announces loss of connection, not a legal chess event.
    if (mqtt.connect(name.c_str(), MAGIC_MQTT_USER, MAGIC_MQTT_PASSWORD,
                     (baseTopic+"/connection").c_str(), 1, true, "offline")) {
      mqtt.subscribe((baseTopic+"/motor/command").c_str(), 1);
      mqtt.publish((baseTopic+"/connection").c_str(), "online", true);
      publishSnapshot();
    }
  }
  if (!mqtt.connected()) {MotorControl::poll(now, false);return;}
  mqtt.loop();
  MotorControl::poll(now, true);
  String id, details; bool ok;
  if (MotorControl::takeResult(id, ok, details)) {
    status(id, ok ? "completed" : "error", details);
    if (ok) lastCompleted[completedIndex++ % 8] = id;
  }
  if (SensorMatrix::consumeChanged() || now-lastSensorReport >= SENSOR_REPORT_INTERVAL_MS) {
    lastSensorReport = now; publishSnapshot();
  }
}
}
