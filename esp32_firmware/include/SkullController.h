#pragma once
#include <Arduino.h>
#include "Config.h"
#include "SmoothServo.h"

class SkullController {
public:
    SkullController() : _lastPacketTime(0), _inFailsafe(false) {}

    void init() {
        Serial.println("[INFO] Inicializando articulaciones de Skull Robot...");

        _mouth.attach(PIN_SERVO_MOUTH, SERVO_MIN_PULSE_US, SERVO_MAX_PULSE_US,
                      MOUTH_MIN_ANGLE, MOUTH_MAX_ANGLE, MOUTH_NEUTRAL_ANGLE,
                      MOUTH_INVERTED, MOUTH_SPEED_STEP);

        _eyebrowLeft.attach(PIN_SERVO_EYEBROW_LEFT, SERVO_MIN_PULSE_US, SERVO_MAX_PULSE_US,
                            EYEBROW_MIN_ANGLE, EYEBROW_MAX_ANGLE, EYEBROW_NEUTRAL_ANGLE,
                            EYEBROW_LEFT_INVERTED, EYEBROW_SPEED_STEP);

        _eyebrowRight.attach(PIN_SERVO_EYEBROW_RIGHT, SERVO_MIN_PULSE_US, SERVO_MAX_PULSE_US,
                             EYEBROW_MIN_ANGLE, EYEBROW_MAX_ANGLE, EYEBROW_NEUTRAL_ANGLE,
                             EYEBROW_RIGHT_INVERTED, EYEBROW_SPEED_STEP);

        if (ENABLE_NECK_SERVO) {
            _neck.attach(PIN_SERVO_NECK, SERVO_MIN_PULSE_US, SERVO_MAX_PULSE_US,
                         NECK_MIN_ANGLE, NECK_MAX_ANGLE, NECK_NEUTRAL_ANGLE,
                         NECK_INVERTED, NECK_SPEED_STEP);
        }

        _lastPacketTime = millis();
        Serial.println("[SUCCESS] Servos energizados en posicion NEUTRAL.");
    }

    void update() {
        _mouth.update();
        _eyebrowLeft.update();
        _eyebrowRight.update();
        if (ENABLE_NECK_SERVO) _neck.update();

        // Verificación de Failsafe (pérdida de señal > 2000 ms)
        if (!_inFailsafe && (millis() - _lastPacketTime > FAILSAFE_TIMEOUT_MS)) {
            _inFailsafe = true;
            Serial.println("[WARNING] Watchdog: Sin datos en 2s. Retornando a NEUTRAL.");
            toNeutral();
        }
    }

    void processLine(const String& rawLine) {
        String line = rawLine;
        line.trim();
        if (line.length() == 0) return;

        _lastPacketTime = millis();
        _inFailsafe = false;

        if (line.equalsIgnoreCase("TEST")) {
            runSelfTest();
            return;
        }

        if (line.startsWith("EXPR:")) {
            String exprName = line.substring(5);
            applyExpression(exprName);
            return;
        }

        // Protocolo: M:<0-60>,CI:<0-180>,CD:<0-180>[,CU:<0-180>]
        parseDirectCommand(line);
    }

    bool applyExpression(const String& exprName) {
        for (size_t i = 0; i < NUM_EXPRESSIONS; ++i) {
            if (exprName.equalsIgnoreCase(PRESET_EXPRESSIONS[i].name)) {
                _mouth.setTarget(PRESET_EXPRESSIONS[i].mouth);
                _eyebrowLeft.setTarget(PRESET_EXPRESSIONS[i].eyebrowLeft);
                _eyebrowRight.setTarget(PRESET_EXPRESSIONS[i].eyebrowRight);
                Serial.printf("[INFO] Expresion aplicada: [%s]\n", PRESET_EXPRESSIONS[i].name);
                return true;
            }
        }
        Serial.printf("[WARNING] Expresion desconocida: '%s'. Ignorada.\n", exprName.c_str());
        return false;
    }

    void toNeutral() {
        _mouth.toNeutral();
        _eyebrowLeft.toNeutral();
        _eyebrowRight.toNeutral();
        if (ENABLE_NECK_SERVO) _neck.toNeutral();
    }

    void runSelfTest() {
        Serial.println("[INFO] >>> INICIANDO AUTODIAGNOSTICO DE SERVOS <<<");
        // 1. Barrido de mandíbula
        Serial.println("[INFO] Test: Apertura y cierre de boca...");
        _mouth.setTarget(MOUTH_MAX_ANGLE);
        waitForServos(800);
        _mouth.setTarget(MOUTH_MIN_ANGLE);
        waitForServos(800);

        // 2. Probar las 5 expresiones dadas de alta
        for (size_t i = 0; i < NUM_EXPRESSIONS; ++i) {
            Serial.printf("[INFO] Test Expresion: [%s]\n", PRESET_EXPRESSIONS[i].name);
            applyExpression(PRESET_EXPRESSIONS[i].name);
            waitForServos(1200);
        }

        toNeutral();
        waitForServos(600);
        Serial.println("[SUCCESS] >>> AUTODIAGNOSTICO COMPLETADO EXITOSAMENTE <<<");
    }

private:
    SmoothServo _mouth;
    SmoothServo _eyebrowLeft;
    SmoothServo _eyebrowRight;
    SmoothServo _neck;
    unsigned long _lastPacketTime;
    bool _inFailsafe;

    void waitForServos(unsigned long durationMs) {
        unsigned long start = millis();
        while (millis() - start < durationMs) {
            update();
            delay(LOOP_TICK_MS);
        }
    }

    void parseDirectCommand(const String& line) {
        int idx = 0;
        while (idx < line.length()) {
            int nextComma = line.indexOf(',', idx);
            if (nextComma == -1) nextComma = line.length();

            String token = line.substring(idx, nextComma);
            token.trim();

            int colon = token.indexOf(':');
            if (colon != -1) {
                String key = token.substring(0, colon);
                float val = token.substring(colon + 1).toFloat();
                key.trim();

                if (key.equalsIgnoreCase("M")) {
                    _mouth.setTarget(val);
                } else if (key.equalsIgnoreCase("CI")) {
                    _eyebrowLeft.setTarget(val);
                } else if (key.equalsIgnoreCase("CD")) {
                    _eyebrowRight.setTarget(val);
                } else if (key.equalsIgnoreCase("CU") && ENABLE_NECK_SERVO) {
                    _neck.setTarget(val);
                }
            }
            idx = nextComma + 1;
        }
    }
};
