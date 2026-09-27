#include <Arduino.h>
#include "Config.h"
#include "SkullController.h"

SkullController skull;
String inputBuffer = "";
unsigned long lastTickTime = 0;

void setup() {
    Serial.begin(115200);
    inputBuffer.reserve(64);

    delay(500); // Pequeña espera para estabilización de fuentes
    Serial.println("\n[INFO] ========================================");
    Serial.println("[INFO]      SKULL ROBOT FIRMWARE v1.0         ");
    Serial.println("[INFO] ========================================");

    skull.init();
    lastTickTime = millis();
}

void loop() {
    // 1. Lectura serie no bloqueante
    while (Serial.available() > 0) {
        char c = static_cast<char>(Serial.read());
        if (c == '\n' || c == '\r') {
            if (inputBuffer.length() > 0) {
                skull.processLine(inputBuffer);
                inputBuffer = "";
            }
        } else {
            if (inputBuffer.length() < 60) {
                inputBuffer += c;
            }
        }
    }

    // 2. Actualización de física a 50 Hz exactos
    unsigned long now = millis();
    if (now - lastTickTime >= LOOP_TICK_MS) {
        lastTickTime = now;
        skull.update();
    }
}
