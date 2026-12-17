#include <Arduino_GFX_Library.h>
#include "pieces.h"
#if __has_include(<bluefruit.h>) && !defined(ARDUINO_ARCH_MBED)
  #include <bluefruit.h>
  #include <Adafruit_TinyUSB.h>
  #define MC_BLUEFRUIT 1
  BLEUart bleuart;
#else
  #include <ArduinoBLE.h>
  #define MC_BLUEFRUIT 0
  BLEService uartService("6e400001-b5a3-f393-e0a9-e50e24dcca9e");
  BLECharacteristic uartRx("6e400002-b5a3-f393-e0a9-e50e24dcca9e", BLEWrite, 20);
#endif
String bleInput; bool bleOverflow=false, bleWasConnected=false, bleReady=false;
// Same pins and working generic SPI implementation as the existing display.
Arduino_DataBus *bus = new Arduino_HWSPI(D3, D1);
Arduino_GFX *gfx = new Arduino_GC9A01(bus, -1, 0, true);
constexpr uint16_t C_BG=0x10C5, C_WHITE=0xEF7D, C_MUTED=0xA5DA, C_GREEN=0x7E75, C_GOLD=0xFE0D, C_RED=0xFBAE, C_BLUE=0x6CFF, C_PANEL=0x2188;
String input,last; bool overflow=false, offline=true; unsigned long lastRx=0;
void center(const String &s,int y,uint8_t size,uint16_t color){
  gfx->setTextSize(size); gfx->setTextColor(color); gfx->setTextWrap(false);
  int16_t x1,y1;uint16_t w,h;gfx->getTextBounds(s.c_str(),0,0,&x1,&y1,&w,&h);
  gfx->setCursor((240-(int)w)/2-x1,y);gfx->print(s);
}
void base(uint16_t c){gfx->fillScreen(C_BG);for(int r=113;r<=116;r++)gfx->drawCircle(120,120,r,c);center("MAGIC CHESS",26,2,C_MUTED);}
void splash(){base(C_BLUE);center("VISION",83,3,C_WHITE);center("SIN ENLACE",133,2,C_GOLD);center("USB / BLE",177,1,C_MUTED);}
bool renderMenu(const String &s) {
  String f[9]; int from=0;
  for(int i=0;i<8;i++){int p=s.indexOf('|',from);if(p<0)return false;f[i]=s.substring(from,p);from=p+1;}
  f[8]=s.substring(from);
  if(f[0]!="MC3" || (f[8]!="B"&&f[8]!="G"&&f[8]!="Y"&&f[8]!="R"))return false;
  const uint16_t accent=f[8]=="G"?C_GREEN:f[8]=="Y"?C_GOLD:f[8]=="R"?C_RED:C_BLUE;
  base(accent);
  center(f[1],49,1,C_WHITE);
  center(f[2],65,1,accent);
  center(f[3].length()?"<  "+f[3]:"",87,1,C_MUTED);
  gfx->fillRoundRect(23,105,194,44,12,C_PANEL);
  gfx->drawRoundRect(23,105,194,44,12,accent);
  center(f[4],120,f[4].length()>14?1:2,C_WHITE);
  center(f[5].length()?f[5]+"  >":"",161,1,C_MUTED);
  center(f[6],183,1,accent);
  center(f[7],205,1,C_MUTED);
  return true;
}
bool render(const String &s){
  if(s.startsWith("MC3|"))return renderMenu(s);
  String f[13];int from=0;for(int i=0;i<12;i++){int p=s.indexOf('|',from);if(p<0)return false;f[i]=s.substring(from,p);from=p+1;}f[12]=s.substring(from);if(f[0]!="MC2" || (f[12]!="0" && f[12]!="1") || (f[7]!="0" && f[7]!="1" && f[7]!="2") || (f[2]!="BLANCAS" && f[2]!="NEGRAS"))return false;
  const String &state=f[1]; int page=f[7].toInt();
  uint16_t accent=C_BLUE;
  if(state=="ERROR"||state=="RECHAZADA"||state=="MATE"||state=="REVISA TABLERO")accent=C_RED;
  else if(state=="CONFIRMA"||state=="ESTABILIZANDO"||state=="EN JAQUE"||f[12]=="1")accent=C_GOLD;
  else if(state=="JUEGA")accent=C_GREEN;
  base(accent);
  if(page==1){
    center("ESTADO",57,2,C_WHITE);center(f[8],83,2,accent);
    center("CAMARA  "+f[9],114,2,C_WHITE);center("MQTT    "+f[10],139,2,C_WHITE);center("RIVAL   "+f[11],164,2,C_WHITE);center("Medias jugadas: "+f[6],197,1,C_MUTED);
  }else if(page==2){
    center("RELOJ",56,2,C_WHITE);center("BLANCAS",84,2,C_MUTED);center("--:--",105,3,C_WHITE);center("NEGRAS",139,2,C_MUTED);center("--:--",160,3,C_WHITE);center("SIN RELOJ ACTIVO",201,1,accent);
  }else{
    center("TURNO "+f[2],49,2,C_WHITE);
    const uint16_t* icon=f[3].length()==1?pieceIcon(f[3][0]):nullptr;
    if(icon)gfx->draw16bitRGBBitmap(88,68,icon,64,64);else center("--",87,3,C_MUTED);
    String move=f[4];if(move.length()>=4&&move!="----")move=move.substring(0,2)+" > "+move.substring(2);
    center(move,134,3,C_WHITE);
    center(f[5],158,1,C_MUTED);
    gfx->fillRoundRect(34,171,172,26,8,C_PANEL);center(state,179,state.length()>13?1:2,accent);
    center(f[12]=="1"?"JAQUE  |  "+f[8]:f[8]+"  |  SIN RELOJ",208,1,C_MUTED);
  }return true;
}
void feed(char c, String &buf, bool &bad) {
  if(c=='\n') {
    buf.trim();
    if(!bad && buf.length() && ((!offline && buf==last)||render(buf))) {
      lastRx=millis(); last=buf; offline=false;
    }
    buf=""; bad=false;
  } else if(!bad) {
    if(buf.length()<240) buf+=c; else {bad=true;buf="";}
  }
}
void setupBLE() {
#if MC_BLUEFRUIT
  Bluefruit.begin(1,0); Bluefruit.setName("MagicChessDisplay");
  bleuart.begin();
  Bluefruit.Advertising.addFlags(BLE_GAP_ADV_FLAGS_LE_ONLY_GENERAL_DISC_MODE);
  Bluefruit.Advertising.addService(bleuart);
  Bluefruit.ScanResponse.addName();
  Bluefruit.Advertising.restartOnDisconnect(true);
  Bluefruit.Advertising.start(0);
  bleReady=true;
#else
  if(!BLE.begin()){Serial.println("BLE init failed; USB remains active");return;}
  BLE.setLocalName("MagicChessDisplay");BLE.setAdvertisedService(uartService);
  uartService.addCharacteristic(uartRx);BLE.addService(uartService);
  BLE.advertise();bleReady=true;
#endif
}
void pollBLE() {
  if(!bleReady)return;
#if MC_BLUEFRUIT
  bool connected=Bluefruit.connected();
  if(connected!=bleWasConnected){bleInput="";bleOverflow=false;bleWasConnected=connected;}
  while(connected && bleuart.available())feed((char)bleuart.read(),bleInput,bleOverflow);
#else
  BLE.poll();
  bool connected=BLE.connected();
  if(connected!=bleWasConnected){bleInput="";bleOverflow=false;bleWasConnected=connected;if(!connected)BLE.advertise();}
  if(connected && uartRx.written()){
    uint8_t bytes[20];int n=uartRx.readValue(bytes,sizeof(bytes));
    for(int i=0;i<n;i++)feed((char)bytes[i],bleInput,bleOverflow);
  }
#endif
}
void setup(){
  pinMode(D6,OUTPUT);digitalWrite(D6,HIGH);gfx->begin(20000000);
  Serial.begin(115200);splash();setupBLE();
}
void loop(){
  while(Serial.available())feed((char)Serial.read(),input,overflow);
  pollBLE();
  if(!offline && millis()-lastRx>5000){offline=true;splash();}
  delay(1);
}
