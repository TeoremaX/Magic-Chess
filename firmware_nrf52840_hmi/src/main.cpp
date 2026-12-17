#include <Arduino.h>
#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_GC9A01A.h>
#include <ArduinoJson.h>

// Pines Seeed Round Display for XIAO (NO CAMBIAR)
#define TFT_CS   D1
#define TFT_DC   D3
#define TFT_RST  -1
#define TFT_BL   D6

// Segunda pantalla circular opcional (comparte SPI; pon a 1 al cablear CS en D4)
#define ENABLE_SECOND_SCREEN 0
#define TFT2_CS  D4

// Pines Encoder EC11 (para cuando lo conectes físicamente)
#define ENC_CLK  D0
#define ENC_DT   D2
#define ENC_SW   D7

Adafruit_GC9A01A tft(TFT_CS, TFT_DC, TFT_RST);
#if ENABLE_SECOND_SCREEN
Adafruit_GC9A01A tft2(TFT2_CS, TFT_DC, TFT_RST);
#endif

enum ScreenState {
  STATE_MENU,
  STATE_SELECT_LEVEL,
  STATE_SELECT_CLOCK,
  STATE_SELECT_COLOR,
  STATE_SEARCHING,
  STATE_PLAYING,
  STATE_PROMOTION
};

ScreenState uiState = STATE_MENU;

// Opciones de configuración offline desde la esfera
const char* MENU_ITEMS[]  = {"BOT LICHESS", "ONLINE LICHESS", "BOT OFFLINE", "LOCAL 2P", "HOME MOTORES"};
const char* MODE_CODES[]  = {"lichess_ai", "lichess_online", "offline_ai", "local_2p", "home_reset"};
const int   MENU_COUNT    = 5;

const char* CLOCK_LABELS[] = {"SIN RELOJ", "10+0 RAPIDA", "15+10 RAPIDA", "5+3 BLITZ"};
const int   CLOCK_SECS[]   = {0, 600, 900, 300};
const int   CLOCK_INCS[]   = {0, 0, 10, 3};
const int   CLOCK_PRESET_COUNT = 4;

const char* COLOR_LABELS[] = {"BLANCAS", "NEGRAS", "ALEATORIO"};
const char* COLOR_CODES[]  = {"white", "black", "random"};

const char* PROMO_LABELS[] = {"DAMA (Q)", "TORRE (R)", "ALFIL (B)", "CABALLO (N)"};
const char* PROMO_CODES[]  = {"q", "r", "b", "n"};

int menuIndex  = 0;
int botLevel   = 3; // 1..8
int clockIndex = 0; // 0 = Sin reloj
int colorIndex = 0; // 0 = Blancas
int promoIndex = 0;

// Estado de partida
String myColor     = "white";
String currentTurn = "white";
String lastMove    = "--";
long wTimeSec      = 0;
long bTimeSec      = 0;
bool useClock      = false;
bool robotBusy     = false;
bool inCheck       = false;
unsigned long lastTickMs = 0;

// Encoder y pulsación larga (1.5 s para volver al menú)
int lastClkState = HIGH;
unsigned long btnDownMs = 0;
bool btnPressed = false;
bool longPressHandled = false;
bool cancelRequestPending = false;
bool abortRequestPending = false;

void sendStartSession() {
  JsonDocument doc;
  bool isOnline = (menuIndex == 1);
  doc["event"]     = isOnline ? "find_match" : "start_game";
  doc["mode"]      = MODE_CODES[menuIndex];
  doc["mode_idx"]  = menuIndex;
  doc["level"]     = botLevel;
  doc["clock_sec"] = CLOCK_SECS[clockIndex];
  doc["clock_inc"] = CLOCK_INCS[clockIndex];
  doc["color"]     = COLOR_CODES[colorIndex];
  serializeJson(doc, Serial);
  Serial.println();
}

void sendSimpleEvent(const char* eventName, const char* k = nullptr, const char* v = nullptr) {
  JsonDocument doc;
  doc["event"] = eventName;
  if (k && v) doc[k] = v;
  serializeJson(doc, Serial);
  Serial.println();
}

void drawCenteredText(Adafruit_GC9A01A& disp, const String& text, int y, uint8_t size, uint16_t color) {
  disp.setTextSize(size);
  disp.setTextColor(color);
  int16_t x1, y1;
  uint16_t w, h;
  disp.getTextBounds(text, 0, y, &x1, &y1, &w, &h);
  disp.setCursor(max(0, (240 - (int)w) / 2), y);
  disp.print(text);
}

void renderClockView(Adafruit_GC9A01A& disp, bool isBlackPerspective) {
  if (robotBusy) {
    disp.fillScreen(0x7800); // Rojo oscuro de seguridad
    disp.drawCircle(120, 120, 116, GC9A01A_RED);
    drawCenteredText(disp, "ATENCION", 58, 2, GC9A01A_YELLOW);
    drawCenteredText(disp, "MOVIENDO", 98, 3, GC9A01A_WHITE);
    drawCenteredText(disp, "PIEZA...", 132, 3, GC9A01A_WHITE);
    drawCenteredText(disp, "No metas la mano", 180, 1, GC9A01A_LIGHTGREY);
    return;
  }

  disp.fillScreen(GC9A01A_BLACK);
  uint16_t ringColor = inCheck ? GC9A01A_RED : ((myColor == currentTurn) ? GC9A01A_GREEN : 0x39E7);
  disp.drawCircle(120, 120, 117, ringColor);
  disp.drawCircle(120, 120, 116, ringColor);

  bool topIsWhite = isBlackPerspective;
  long topSec = topIsWhite ? wTimeSec : bTimeSec;
  long botSec = topIsWhite ? bTimeSec : wTimeSec;

  // Cabecera rival / jugador superior
  char topBuf[20];
  if (useClock) snprintf(topBuf, sizeof(topBuf), "%s %02ld:%02ld", topIsWhite ? "B" : "N", topSec / 60, topSec % 60);
  else snprintf(topBuf, sizeof(topBuf), "%s (LIBRE)", topIsWhite ? "BLANCAS" : "NEGRAS");
  drawCenteredText(disp, topBuf, 34, 2, GC9A01A_LIGHTGREY);

  // Estado del turno o aviso de Jaque
  if (inCheck) {
    drawCenteredText(disp, "!! JAQUE !!", 68, 2, GC9A01A_RED);
  } else if (menuIndex == 3) {
    drawCenteredText(disp, currentTurn == "white" ? "TURNO BLANCAS" : "TURNO NEGRAS", 68, 2, GC9A01A_GREEN);
  } else {
    bool myTurn = (myColor == currentTurn);
    drawCenteredText(disp, myTurn ? "TU TURNO" : "PENSANDO...", 68, 2, myTurn ? GC9A01A_GREEN : GC9A01A_ORANGE);
  }

  // Última jugada en grande
  drawCenteredText(disp, lastMove, 104, 3, GC9A01A_CYAN);

  // Reloj inferior (jugador local)
  if (useClock) {
    char botBuf[16];
    snprintf(botBuf, sizeof(botBuf), "%02ld:%02ld", botSec / 60, botSec % 60);
    drawCenteredText(disp, botBuf, 152, 3, GC9A01A_WHITE);
  } else {
    drawCenteredText(disp, "MODO LIBRE", 156, 2, GC9A01A_WHITE);
  }

  drawCenteredText(disp, abortRequestPending ? "Abandonando..." : "[Mantener 2s: Salir]",
                   196, 1, 0x7BEF);
}

void renderScreen() {
  if (uiState == STATE_PLAYING) {
    renderClockView(tft, myColor == "black");
    #if ENABLE_SECOND_SCREEN
    renderClockView(tft2, true);
    #endif
    return;
  }

  tft.fillScreen(GC9A01A_BLACK);
  tft.drawCircle(120, 120, 118, 0x39E7);

  if (uiState == STATE_MENU) {
    drawCenteredText(tft, "MAGIC CHESS", 42, 2, GC9A01A_CYAN);
    tft.fillRoundRect(20, 96, 200, 44, 10, 0x03EF);
    drawCenteredText(tft, MENU_ITEMS[menuIndex], 110, 2, GC9A01A_WHITE);
    drawCenteredText(tft, "< Gira | Pulsa >", 174, 1, GC9A01A_LIGHTGREY);
  }
  else if (uiState == STATE_SELECT_LEVEL) {
    drawCenteredText(tft, "NIVEL DEL BOT", 46, 2, GC9A01A_CYAN);
    tft.fillRoundRect(55, 92, 130, 52, 10, 0x03EF);
    drawCenteredText(tft, "NV " + String(botLevel), 106, 3, GC9A01A_YELLOW);
    drawCenteredText(tft, "1 (Facil) - 8 (Pro)", 174, 1, GC9A01A_LIGHTGREY);
  }
  else if (uiState == STATE_SELECT_CLOCK) {
    drawCenteredText(tft, "TIEMPO / RELOJ", 46, 2, GC9A01A_CYAN);
    tft.fillRoundRect(20, 96, 200, 44, 10, 0x03EF);
    drawCenteredText(tft, CLOCK_LABELS[clockIndex], 110, 2, GC9A01A_WHITE);
    drawCenteredText(tft, "< Gira | Pulsa >", 174, 1, GC9A01A_LIGHTGREY);
  }
  else if (uiState == STATE_SELECT_COLOR) {
    drawCenteredText(tft, "ELIGE COLOR", 46, 2, GC9A01A_CYAN);
    tft.fillRoundRect(30, 96, 180, 44, 10, 0x03EF);
    drawCenteredText(tft, COLOR_LABELS[colorIndex], 110, 2, GC9A01A_WHITE);
    drawCenteredText(tft, "Pulsa para empezar", 174, 1, GC9A01A_GREEN);
  }
  else if (uiState == STATE_SEARCHING) {
    drawCenteredText(tft, "LICHESS ONLINE", 66, 2, GC9A01A_YELLOW);
    drawCenteredText(tft, "Buscando rival...", 114, 2, GC9A01A_WHITE);
    drawCenteredText(tft, cancelRequestPending ? "Cancelando..." : "Pulsa para cancelar",
                     168, 1, GC9A01A_LIGHTGREY);
  }
  else if (uiState == STATE_PROMOTION) {
    tft.drawCircle(120, 120, 116, GC9A01A_YELLOW);
    drawCenteredText(tft, "CORONACION", 46, 2, GC9A01A_YELLOW);
    tft.fillRoundRect(30, 98, 180, 44, 10, 0x7BE0);
    drawCenteredText(tft, PROMO_LABELS[promoIndex], 112, 2, GC9A01A_BLACK);
    drawCenteredText(tft, "Elige pieza y pulsa", 174, 1, GC9A01A_WHITE);
  }
}

void rotateEncoder(int dir) {
  if (uiState == STATE_MENU) {
    menuIndex = (menuIndex + dir + MENU_COUNT) % MENU_COUNT;
  } else if (uiState == STATE_SELECT_LEVEL) {
    botLevel = constrain(botLevel + dir, 1, 8);
  } else if (uiState == STATE_SELECT_CLOCK) {
    clockIndex = (clockIndex + dir + CLOCK_PRESET_COUNT) % CLOCK_PRESET_COUNT;
  } else if (uiState == STATE_SELECT_COLOR) {
    colorIndex = (colorIndex + dir + 3) % 3;
  } else if (uiState == STATE_PROMOTION) {
    promoIndex = (promoIndex + dir + 4) % 4;
  }
  renderScreen();
}

void requestSearchCancel() {
  if (!cancelRequestPending) {
    cancelRequestPending = true;
    sendSimpleEvent("cancel_search");
  }
}

void requestGameAbort() {
  if (!abortRequestPending) {
    abortRequestPending = true;
    sendSimpleEvent("abort_game");
  }
}

void onShortPress() {
  if (uiState == STATE_MENU) {
    if (menuIndex == 4) {
      sendSimpleEvent("command", "cmd", "home_reset");
    } else if (menuIndex == 0 || menuIndex == 2) {
      uiState = STATE_SELECT_LEVEL;
    } else {
      uiState = STATE_SELECT_CLOCK;
    }
  }
  else if (uiState == STATE_SELECT_LEVEL) {
    uiState = STATE_SELECT_CLOCK;
  }
  else if (uiState == STATE_SELECT_CLOCK) {
    if (menuIndex == 3) { // Local 2P empieza directo tras elegir reloj
      colorIndex = 0;
      myColor = "white"; currentTurn = "white"; lastMove = "LOCAL";
      useClock = (CLOCK_SECS[clockIndex] > 0);
      wTimeSec = bTimeSec = CLOCK_SECS[clockIndex];
      cancelRequestPending = false;
      abortRequestPending = false;
      lastTickMs = millis();
      uiState = STATE_PLAYING;
      sendStartSession();
    } else {
      uiState = STATE_SELECT_COLOR;
    }
  }
  else if (uiState == STATE_SELECT_COLOR) {
    myColor = (colorIndex == 1) ? "black" : "white";
    currentTurn = "white";
    lastMove = (menuIndex == 1) ? "ONLINE" : ("BOT NV" + String(botLevel));
    useClock = (CLOCK_SECS[clockIndex] > 0);
    wTimeSec = bTimeSec = CLOCK_SECS[clockIndex];
    inCheck = false;
    robotBusy = false;
    cancelRequestPending = false;
    abortRequestPending = false;
    lastTickMs = millis();
    uiState = (menuIndex == 1) ? STATE_SEARCHING : STATE_PLAYING;
    sendStartSession();
  }
  else if (uiState == STATE_SEARCHING) {
    requestSearchCancel();
  }
  else if (uiState == STATE_PLAYING) {
    sendSimpleEvent("confirm");
  }
  else if (uiState == STATE_PROMOTION) {
    sendSimpleEvent("promotion_selected", "piece", PROMO_CODES[promoIndex]);
    uiState = STATE_PLAYING;
  }
  renderScreen();
}

void onLongPress() {
  if (uiState == STATE_PLAYING) {
    requestGameAbort();
  } else if (uiState == STATE_SEARCHING) {
    requestSearchCancel();
  } else if (uiState != STATE_MENU) {
    uiState = STATE_MENU;
    renderScreen();
  }
}

void handleSerialInput() {
  while (Serial.available()) {
    int peeked = Serial.peek();
    if (peeked == '\r' || peeked == '\n' || peeked == ' ') {
      Serial.read();
      continue;
    }

    // Controles rápidos desde teclado en Monitor Serie (a/d/w/s) sin afectar a JSON
    if (peeked != '{') {
      char c = (char)Serial.read();
      if (c == 'd' || c == 'D') rotateEncoder(1);
      else if (c == 'a' || c == 'A') rotateEncoder(-1);
      else if (c == 'w' || c == 'W') onShortPress();
      else if (c == 's' || c == 'S') onLongPress();
      continue;
    }

    String line = Serial.readStringUntil('\n');
    line.trim();
    if (!line.startsWith("{")) continue;

    JsonDocument doc;
    if (deserializeJson(doc, line) != DeserializationError::Ok) return;

    const char* ev = doc["event"] | "";
    if (strcmp(ev, "start_rejected") == 0) {
      cancelRequestPending = false;
      abortRequestPending = false;
      uiState = STATE_MENU;
      renderScreen();
    }
    else if (strcmp(ev, "color_assigned") == 0) {
      myColor = doc["your_color"] | "white";
      renderScreen();
    }
    else if (strcmp(ev, "search_cancelled") == 0) {
      cancelRequestPending = false;
      if (uiState == STATE_SEARCHING) uiState = STATE_MENU;
      renderScreen();
    }
    else if (strcmp(ev, "search_cancel_failed") == 0) {
      cancelRequestPending = false;
      renderScreen();
    }
    else if (strcmp(ev, "game_ended") == 0) {
      abortRequestPending = false;
      cancelRequestPending = false;
      uiState = STATE_MENU;
      renderScreen();
    }
    else if (strcmp(ev, "abort_rejected") == 0) {
      abortRequestPending = false;
      renderScreen();
    }
    else if (strcmp(ev, "match_assigned") == 0) {
      cancelRequestPending = false;
      abortRequestPending = false;
      myColor     = doc["your_color"] | "white";
      currentTurn = "white";
      lastMove    = "INICIO";
      long t      = doc["time_sec"] | CLOCK_SECS[clockIndex];
      useClock    = (t > 0);
      wTimeSec    = t;
      bTimeSec    = t;
      inCheck     = false;
      robotBusy   = false;
      lastTickMs  = millis();
      uiState     = STATE_PLAYING;
      renderScreen();
    }
    else if (strcmp(ev, "move_update") == 0) {
      lastMove    = doc["uci"] | (doc["last_move"] | "--");
      currentTurn = doc["turn"] | "white";
      if (!doc["wtime"].isNull()) wTimeSec = (long)doc["wtime"] / 1000;
      if (!doc["btime"].isNull()) bTimeSec = (long)doc["btime"] / 1000;
      inCheck     = doc["in_check"] | false;
      robotBusy   = false;
      renderScreen();
    }
    else if (strcmp(ev, "robot_busy") == 0) {
      robotBusy = doc["busy"] | false;
      renderScreen();
    }
    else if (strcmp(ev, "promotion_required") == 0) {
      promoIndex = 0;
      uiState = STATE_PROMOTION;
      renderScreen();
    }
  }
}

void handleEncoder() {
  int clkState = digitalRead(ENC_CLK);
  if (clkState != lastClkState && clkState == LOW) {
    int dir = (digitalRead(ENC_DT) != clkState) ? 1 : -1;
    rotateEncoder(dir);
  }
  lastClkState = clkState;

  bool isLow = (digitalRead(ENC_SW) == LOW);
  if (isLow && !btnPressed) {
    btnPressed = true;
    longPressHandled = false;
    btnDownMs = millis();
  } else if (isLow && btnPressed && !longPressHandled && (millis() - btnDownMs >= 1500)) {
    longPressHandled = true;
    onLongPress();
  } else if (!isLow && btnPressed) {
    btnPressed = false;
    if (!longPressHandled && (millis() - btnDownMs > 40)) {
      onShortPress();
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(TFT_BL, OUTPUT);
  digitalWrite(TFT_BL, HIGH);

  pinMode(ENC_CLK, INPUT_PULLUP);
  pinMode(ENC_DT, INPUT_PULLUP);
  pinMode(ENC_SW, INPUT_PULLUP);
  lastClkState = digitalRead(ENC_CLK);

  tft.begin();
  tft.setRotation(0);
  #if ENABLE_SECOND_SCREEN
  tft2.begin();
  tft2.setRotation(0);
  #endif
  renderScreen();
}

void loop() {
  handleSerialInput();
  handleEncoder();

  if (uiState == STATE_PLAYING && useClock && (millis() - lastTickMs >= 1000)) {
    lastTickMs += 1000;
    if (currentTurn == "white" && wTimeSec > 0) wTimeSec--;
    else if (currentTurn == "black" && bTimeSec > 0) bTimeSec--;
    renderScreen();
  }
}

















































































































































