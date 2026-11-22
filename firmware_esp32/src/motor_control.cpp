#include "motor_control.h"
#include "config.h"
#if MAGIC_ENABLE_MOTORS
#include <AccelStepper.h>
#include <ESP32Servo.h>
#endif

namespace {
String activeId;
String resultId, resultDetail;
bool resultWaiting = false, resultOK = false;
bool isBusy = false, isHomed = false;

void finish(bool ok, const String &detail) {
  resultId = activeId; resultOK = ok; resultDetail = detail;
  resultWaiting = true; isBusy = false; activeId = "";
}
#if MAGIC_ENABLE_MOTORS
AccelStepper xMotor(AccelStepper::DRIVER, PIN_X_STEP, PIN_X_DIR);
AccelStepper yMotor(AccelStepper::DRIVER, PIN_Y_STEP, PIN_Y_DIR);
Servo magnet;
enum Phase { IDLE, HOMING, GO_START, ENGAGE_WAIT, TRAVEL, RELEASE_WAIT };
Phase phase = IDLE;
uint32_t phaseStart = 0;
bool xHome = false, yHome = false;
struct GridPoint { int x; int y; };
GridPoint path[MAX_WAYPOINTS];
uint8_t count = 0, indexPoint = 0;

void drivers(bool turnOn) {
  digitalWrite(PIN_X_ENABLE, turnOn ? LOW : HIGH);
  digitalWrite(PIN_Y_ENABLE, turnOn ? LOW : HIGH);
}
bool moveToPoint(uint8_t n) {
  long xx = ORIGIN_X_STEPS + path[n].x * STEPS_PER_FILE;
  long yy = ORIGIN_Y_STEPS + path[n].y * STEPS_PER_RANK;
  if (xx < X_MIN_STEPS || xx > X_MAX_STEPS || yy < Y_MIN_STEPS || yy > Y_MAX_STEPS) return false;
  xMotor.moveTo(xx); yMotor.moveTo(yy); return true;
}
bool atTarget() {return xMotor.distanceToGo() == 0 && yMotor.distanceToGo() == 0;}
void stopNow() {
  xMotor.moveTo(xMotor.currentPosition());
  yMotor.moveTo(yMotor.currentPosition());
  drivers(false);
  phase = IDLE;
  // No automatic movement on reconnection; position requires inspection.
  isHomed = false;
}
#endif
}

namespace MotorControl {
void begin() {
#if MAGIC_ENABLE_MOTORS
  pinMode(PIN_X_ENABLE, OUTPUT); pinMode(PIN_Y_ENABLE, OUTPUT);
  drivers(false);
  pinMode(PIN_LIMIT_X, INPUT_PULLUP); pinMode(PIN_LIMIT_Y, INPUT_PULLUP);
  xMotor.setMaxSpeed(MOTOR_MAX_SPEED); yMotor.setMaxSpeed(MOTOR_MAX_SPEED);
  xMotor.setAcceleration(MOTOR_ACCELERATION); yMotor.setAcceleration(MOTOR_ACCELERATION);
  magnet.setPeriodHertz(50);
  magnet.attach(PIN_SERVO, 500, 2400);
  magnet.write(SERVO_RELEASE_DEG);
#endif
}
bool enabled() { return MAGIC_ENABLE_MOTORS != 0; }
bool homed() { return isHomed; }
bool busy() { return isBusy; }

bool start(JsonObjectConst command, String &problem) {
  if (!enabled()) {problem = "motor hardware disabled in config.h"; return false;}
  if (isBusy) {problem = "motor busy"; return false;}
  const char* type = command["type"] | "";
  activeId = String(command["command_id"] | "");
  if (activeId.length() == 0) {problem = "missing command_id";return false;}
#if MAGIC_ENABLE_MOTORS
  if (strcmp(type, "home") == 0) {
    drivers(true);
    xHome = yHome = false;
    phaseStart = millis();
    xMotor.setSpeed(-HOMING_SPEED); yMotor.setSpeed(-HOMING_SPEED);
    phase = HOMING; isBusy = true; isHomed = false;
    return true;
  }
  if (strcmp(type, "transfer") != 0) {problem = "unsupported command"; return false;}
  if (!isHomed) {problem = "home both axes before any transfer"; return false;}
  JsonArrayConst waypoints = command["waypoints"].as<JsonArrayConst>();
  if (waypoints.isNull() || waypoints.size() < 2 || waypoints.size() > MAX_WAYPOINTS) {
    problem = "invalid waypoint count"; return false;
  }
  count = 0;
  for (JsonVariantConst item : waypoints) {
    if (!item["x"].is<int>() || !item["y"].is<int>()) {problem = "invalid waypoint coordinates"; return false;}
    int xx = item["x"].as<int>(), yy = item["y"].as<int>();
    long xSteps = ORIGIN_X_STEPS + long(xx) * STEPS_PER_FILE;
    long ySteps = ORIGIN_Y_STEPS + long(yy) * STEPS_PER_RANK;
    if (xSteps < X_MIN_STEPS || xSteps > X_MAX_STEPS ||
        ySteps < Y_MIN_STEPS || ySteps > Y_MAX_STEPS) {problem = "waypoint outside calibrated axis limits"; return false;}
    path[count++] = {xx, yy};
  }
  indexPoint = 0;
  drivers(true);
  magnet.write(SERVO_RELEASE_DEG);
  if (!moveToPoint(0)) {drivers(false);problem = "invalid initial target";return false;}
  phase = GO_START; isBusy = true;
  return true;
#else
  (void)type;
  problem = "motor hardware disabled";
  return false;
#endif
}

void poll(uint32_t now, bool mqttConnected) {
#if MAGIC_ENABLE_MOTORS
  if (!isBusy) return;
  if (!mqttConnected) {abort("MQTT lost during motor command");return;}
  if (phase == HOMING) {
    if (now - phaseStart > HOMING_TIMEOUT_MS) {abort("homing timeout");return;}
    if (!xHome) {
      if (digitalRead(PIN_LIMIT_X) == LOW) {xHome = true; xMotor.setCurrentPosition(0);}
      else xMotor.runSpeed();
    }
    if (!yHome) {
      if (digitalRead(PIN_LIMIT_Y) == LOW) {yHome = true; yMotor.setCurrentPosition(0);}
      else yMotor.runSpeed();
    }
    if (xHome && yHome) {isHomed = true; drivers(false); phase = IDLE; finish(true, "homing complete");}
    return;
  }
  xMotor.run(); yMotor.run();
  if (phase == GO_START && atTarget()) {
    magnet.write(SERVO_PICK_DEG); phaseStart = now; phase = ENGAGE_WAIT;
  } else if (phase == ENGAGE_WAIT && now - phaseStart >= SERVO_WAIT_MS) {
    indexPoint = 1;
    moveToPoint(indexPoint);
    phase = TRAVEL;
  } else if (phase == TRAVEL && atTarget()) {
    if (++indexPoint < count) moveToPoint(indexPoint);
    else {magnet.write(SERVO_RELEASE_DEG); phaseStart = now; phase = RELEASE_WAIT;}
  } else if (phase == RELEASE_WAIT && now - phaseStart >= SERVO_WAIT_MS) {
    drivers(false); phase = IDLE; finish(true, "transfer complete");
  }
#else
  (void)now; (void)mqttConnected;
#endif
}

void abort(const char* why) {
#if MAGIC_ENABLE_MOTORS
  stopNow();
#endif
  if (isBusy) finish(false, String(why));
}

bool takeResult(String &id, bool &ok, String &detail) {
  if (!resultWaiting) return false;
  id = resultId; ok = resultOK; detail = resultDetail;
  resultWaiting = false; return true;
}
}
