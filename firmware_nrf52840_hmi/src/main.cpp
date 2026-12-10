#include <Arduino.h>
#include <SPI.h>
#include <Adafruit_GFX.h>
#include <Adafruit_GC9A01A.h>
#include <ArduinoJson.h>

// Pines Seeed Round Display for XIAO
#define TFT_CS   D1
#define TFT_DC   D3
#define TFT_RST  -1
#define TFT_BL   D6

// Pines Encoder EC11 (usando los 3 pines libres del XIAO)
#define ENC_CLK  D0
#define ENC_DT   D2
#define ENC_SW   D7

Adafruit_GC9A01A tft(TFT_CS, TFT_DC, TFT_RST);

enum ScreenState {
  STATE_MENU,
  STATE_SEARCHING,
  STATE_PLAYING,
  STATE_PROMOTION
};

ScreenState uiState = STATE_MENU;

// Menú principal
const char* MENU_ITEMS[] = {"ONLINE AZURE", "VS BOT (IA)", "LOCAL 2P", "HOME MOTORES"};
const int MENU_COUNT = 4;
int menuIndex = 0;

// Coronación
const char* PROMO_LABELS[] = {"DAMA (Q)", "TORRE (R)", "ALFIL (B)", "CABALLO (N)"};
const char* PROMO_CODES[]  = {"q", "r", "b", "n"};
int promoIndex = 0;

// Estado de partida
String myColor = "white";
String currentTurn = "white";
String lastMove = "--";
int remainingSec = 300;
unsigned long lastTickMs = 0;

// Encoder
int lastClkState = HIGH;
unsigned long lastBtnMs = 0;

void sendJsonEvent(const char* eventName, const char* extraKey = nullptr, const char* extraVal = nullptr, int modeVal = -1) {
  JsonDocument doc;
  doc["event"] = eventName;
  if (modeVal >= 0) {
    doc["mode"] = modeVal;
    doc["sub"] = 0;
  }
  if (extraKey && extraVal) {
    doc[extraKey] = extraVal;
  }
  serializeJson(doc, Serial);
  Serial.println();
}

void drawCenteredText(const String& text, int y, uint8_t size, uint16_t color) {
  tft.setTextSize(size);
  tft.setTextColor(color);
  int16_t x1, y1;
  uint16_t w, h;
  tft.getTextBounds(text, 0, y, &x1, &y1, &w, &h);
  tft.setCursor((240 - w) / 2, y);
  tft.print(text);
}

void renderScreen() {
  tft.fillScreen(GC9A01A_BLACK);
  tft.drawCircle(120, 120, 118, 0x39E7);

  if (uiState == STATE_MENU) {
    drawCenteredText("MAGIC CHESS", 42, 2, GC9A01A_CYAN);
    tft.fillRoundRect(24, 96, 192, 44, 10, 0x03EF);
    drawCenteredText(MENU_ITEMS[menuIndex], 110, 2, GC9A01A_WHITE);
    drawCenteredText("< Gira | Pulsa >", 174, 1, GC9A01A_LIGHTGREY);
  }
  else if (uiState == STATE_SEARCHING) {
    drawCenteredText("AZURE LOBBY", 68, 2, GC9A01A_YELLOW);
    drawCenteredText("Buscando rival...", 114, 2, GC9A01A_WHITE);
    drawCenteredText("Pulsa para cancelar", 168, 1, GC9A01A_LIGHTGREY);
  }
  else if (uiState == STATE_PLAYING) {
    bool isWhite = (myColor == "white");
    tft.fillRoundRect(52, 26, 136, 26, 8, isWhite ? GC9A01A_WHITE : 0x2104);
    drawCenteredText(isWhite ? "BLANCAS" : "NEGRAS", 32, 2, isWhite ? GC9A01A_BLACK : GC9A01A_WHITE);

    bool myTurn = (myColor == currentTurn);
    drawCenteredText(myTurn ? "TU TURNO" : "RIVAL...", 72, 2, myTurn ? GC9A01A_GREEN : GC9A01A_ORANGE);

    drawCenteredText(lastMove, 112, 3, GC9A01A_CYAN);

    char clkBuf[12];
    snprintf(clkBuf, sizeof(clkBuf), "%02d:%02d", remainingSec / 60, remainingSec % 60);
    drawCenteredText(clkBuf, 162, 2, GC9A01A_WHITE);
    drawCenteredText(myTurn ? "[Pulsa confirmar]" : "[Esperando]", 194, 1, GC9A01A_LIGHTGREY);
  }
  else if (uiState == STATE_PROMOTION) {
    tft.drawCircle(120, 120, 116, GC9A01A_YELLOW);
    drawCenteredText("CORONACION", 46, 2, GC9A01A_YELLOW);
    tft.fillRoundRect(30, 98, 180, 44, 10, 0x7BE0);
    drawCenteredText(PROMO_LABELS[promoIndex], 112, 2, GC9A01A_BLACK);
    drawCenteredText("Elige pieza y pulsa", 174, 1, GC9A01A_WHITE);
  }
}

void handleSerialInput() {
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (!line.startsWith("{")) return;

  JsonDocument doc;
  if (deserializeJson(doc, line) != DeserializationError::Ok) return;

  const char* ev = doc["event"] | "";
  if (strcmp(ev, "match_assigned") == 0) {
    myColor = doc["your_color"] | "white";
    currentTurn = "white";
    lastMove = "INICIO";
    remainingSec = doc["time_sec"] | 300;
    lastTickMs = millis();
    uiState = STATE_PLAYING;
    renderScreen();
  }
  else if (strcmp(ev, "move_update") == 0) {
    lastMove = doc["uci"] | "--";
    currentTurn = doc["turn"] | "white";
    renderScreen();
  }
  else if (strcmp(ev, "promotion_required") == 0) {
    promoIndex = 0;
    uiState = STATE_PROMOTION;
    renderScreen();
  }
}

void handleEncoder() {
  int clkState = digitalRead(ENC_CLK);
  if (clkState != lastClkState && clkState == LOW) {
    int dir = (digitalRead(ENC_DT) != clkState) ? 1 : -1;
    if (uiState == STATE_MENU) {
      menuIndex = (menuIndex + dir + MENU_COUNT) % MENU_COUNT;
      renderScreen();
    } else if (uiState == STATE_PROMOTION) {
      promoIndex = (promoIndex + dir + 4) % 4;
      renderScreen();
    }
  }
  lastClkState = clkState;

  if (digitalRead(ENC_SW) == LOW && (millis() - lastBtnMs > 300)) {
    lastBtnMs = millis();
    if (uiState == STATE_MENU) {
      if (menuIndex == 0) {
        uiState = STATE_SEARCHING;
        renderScreen();
        sendJsonEvent("find_match");
      } else if (menuIndex == 1) {
        myColor = "white"; currentTurn = "white"; lastMove = "VS BOT"; remainingSec = 300;
        uiState = STATE_PLAYING;
        renderScreen();
        sendJsonEvent("start_game", nullptr, nullptr, 1);
      } else if (menuIndex == 2) {
        myColor = "white"; currentTurn = "white"; lastMove = "LOCAL"; remainingSec = 300;
        uiState = STATE_PLAYING;
        renderScreen();
        sendJsonEvent("start_game", nullptr, nullptr, 2);
      } else if (menuIndex == 3) {
        sendJsonEvent("command", "cmd", "home_reset");
      }
    }
    else if (uiState == STATE_SEARCHING) {
      uiState = STATE_MENU;
      renderScreen();
    }
    else if (uiState == STATE_PLAYING) {
      sendJsonEvent("confirm");
    }
    else if (uiState == STATE_PROMOTION) {
      sendJsonEvent("promotion_selected", "piece", PROMO_CODES[promoIndex]);
      uiState = STATE_PLAYING;
      renderScreen();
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
  renderScreen();
}

void loop() {
  handleSerialInput();
  handleEncoder();

  if (uiState == STATE_PLAYING && remainingSec > 0 && (millis() - lastTickMs >= 1000)) {
    lastTickMs += 1000;
    remainingSec--;
    renderScreen();
  }
}