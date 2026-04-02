#include <SPI.h>
#include <Ethernet.h>
#include <ArduinoJson.h>

// ── CHANGE THIS PER BOARD ──
#define POD_ID 1  // 1 through 8

// ── NETWORK CONFIG ──
byte mac[] = { 0xDE, 0xAD, 0xBE, 0xEF, 0xFE, POD_ID };
IPAddress ip(192, 168, 1, 100 + POD_ID);     // Pod 1 = .101, Pod 2 = .102, etc
IPAddress server(192, 168, 1, 200);           // Raspberry Pi IP — change this
const int SERVER_PORT = 5000;

// ── PINS ──
#define BUTTON_PIN 4
#define LED_PIN 2

// ── STATE ──
EthernetClient client;
bool lastButtonState = HIGH;
unsigned long lastDebounce = 0;
const unsigned long DEBOUNCE_MS = 50;

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);

  Ethernet.begin(mac, ip);
  delay(1000);
  
  Serial.print("Pod ");
  Serial.print(POD_ID);
  Serial.print(" online at ");
  Serial.println(Ethernet.localIP());

  // Blink LED to confirm boot
  for (int i = 0; i < 3; i++) {
    digitalWrite(LED_PIN, HIGH); delay(200);
    digitalWrite(LED_PIN, LOW);  delay(200);
  }
}

void loop() {
  bool reading = digitalRead(BUTTON_PIN);

  if (reading != lastButtonState) {
    lastDebounce = millis();
  }

  if ((millis() - lastDebounce) > DEBOUNCE_MS) {
    if (reading == LOW) {  // Button pressed (pulled low)
      sendButtonPress();
      delay(300);  // Prevent double fire
    }
  }

  lastButtonState = reading;
}

void sendButtonPress() {
  Serial.println("Button pressed — sending to Pi...");
  
  digitalWrite(LED_PIN, HIGH);  // Flash LED on press

  if (client.connect(server, SERVER_PORT)) {
    // Build JSON payload
    String payload = "{\"pod_id\":" + String(POD_ID) + "}";
    
    // HTTP POST
    client.println("POST /button_press HTTP/1.1");
    client.println("Host: 192.168.1.200");
    client.println("Content-Type: application/json");
    client.print("Content-Length: ");
    client.println(payload.length());
    client.println("Connection: close");
    client.println();
    client.println(payload);

    // Wait for response
    unsigned long timeout = millis();
    while (client.available() == 0) {
      if (millis() - timeout > 2000) {
        Serial.println("Timeout!");
        break;
      }
    }

    client.stop();
    Serial.println("Sent OK");
  } else {
    Serial.println("Connection failed!");
  }

  digitalWrite(LED_PIN, LOW);
}
