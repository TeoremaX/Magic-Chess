// XIAO ESP32-C6. Standalone diagnostic; no BLE, PWM or game events.
#include <Arduino.h>
constexpr int A=D8,B=D9,SW=D10;
int lastA,lastB,lastSW; unsigned long na=0,nb=0,ns=0,lastPrint=0;
void setup(){
  Serial.begin(115200);
  pinMode(A,INPUT_PULLUP);pinMode(B,INPUT_PULLUP);pinMode(SW,INPUT_PULLUP);
  lastA=digitalRead(A);lastB=digitalRead(B);lastSW=digitalRead(SW);
}
void loop(){
  int a=digitalRead(A),b=digitalRead(B),sw=digitalRead(SW);
  bool changed=a!=lastA||b!=lastB||sw!=lastSW;
  if(a!=lastA)na++;if(b!=lastB)nb++;if(sw!=lastSW)ns++;
  if(changed||millis()-lastPrint>=500){
    lastPrint=millis();
    Serial.printf("A=%d B=%d SW=%d | cambios A=%lu B=%lu SW=%lu\n",a,b,sw,na,nb,ns);
  }
  lastA=a;lastB=b;lastSW=sw;delay(1);
}
