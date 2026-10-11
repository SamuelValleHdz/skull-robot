#pragma once
#include <Arduino.h>
#include "Config.h"
#include "SmoothServo.h"

class SkullController {
public:
    SkullController() 
        : _lastPacketTime(0), _inFailsafe(false),
          _trajectoryLength(0), _currentFrameIndex(0),
          _isPlayingTrajectory(false), _lastFrameTime(0) {}

    void init() {
        Serial.println("[INFO] Inicializando articulaciones de Skull Robot...");

        _mouth.attach(PIN_SERVO_MOUTH, SERVO_MIN_PULSE_US, SERVO_MAX_PULSE_US,
                      MOUTH_MIN_ANGLE, MOUTH_MAX_ANGLE, MOUTH_NEUTRAL_ANGLE,
                      MOUTH_INVERTED, MOUTH_SPEED_STEP);

        _eyebrowLeft.attach(PIN_SERVO_EYEBROW_LEFT, SERVO_MIN_PULSE_US, SERVO_MAX_PULSE_US,
                            EYEBROW_MIN_ANGLE, EYEBROW_MAX_ANGLE, EYEBROW_LEFT_NEUTRAL_ANGLE,
                            EYEBROW_LEFT_INVERTED, EYEBROW_SPEED_STEP);

        _eyebrowRight.attach(PIN_SERVO_EYEBROW_RIGHT, SERVO_MIN_PULSE_US, SERVO_MAX_PULSE_US,
                             EYEBROW_MIN_ANGLE, EYEBROW_MAX_ANGLE, EYEBROW_RIGHT_NEUTRAL_ANGLE,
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
        // 1. Reproducción de trayectoria sincronizada (Timeline frame a frame)
        if (_isPlayingTrajectory) {
            unsigned long now = millis();
            if (now - _lastFrameTime >= FRAME_INTERVAL_MS) {
                _lastFrameTime = now;
                if (_currentFrameIndex < _trajectoryLength) {
                    _mouth.setTarget(_mouthTrajectory[_currentFrameIndex]);
                    _currentFrameIndex++;
                } else {
                    _isPlayingTrajectory = false;
                    _mouth.toNeutral();
                }
            }
        }

        _mouth.update();
        _eyebrowLeft.update();
        _eyebrowRight.update();
        if (ENABLE_NECK_SERVO) _neck.update();

        // Verificación de Failsafe (pérdida de señal > 2000 ms, solo si no hay timeline activo)
        if (!_inFailsafe && !_isPlayingTrajectory && (millis() - _lastPacketTime > FAILSAFE_TIMEOUT_MS)) {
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

        if (line.startsWith("SEQ:")) {
            parseSequenceCommand(line);
            return;
        }

        // Si es comando directo, cancela cualquier animación previa
        _isPlayingTrajectory = false;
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
        _isPlayingTrajectory = false;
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

    // Timeline / Sequence Buffering
    static constexpr size_t MAX_TRAJECTORY_FRAMES = 512;
    static constexpr unsigned long FRAME_INTERVAL_MS = 40; // 25 FPS (40ms por frame)
    float _mouthTrajectory[MAX_TRAJECTORY_FRAMES];
    size_t _trajectoryLength;
    size_t _currentFrameIndex;
    bool _isPlayingTrajectory;
    unsigned long _lastFrameTime;

    void waitForServos(unsigned long durationMs) {
        unsigned long start = millis();
        while (millis() - start < durationMs) {
            update();
            delay(LOOP_TICK_MS);
        }
    }

    void parseSequenceCommand(const String& line) {
        // Formato: SEQ:CI=75,CD=80|0,2,5,10,12,12,10,6,2,0...
        int pipeIdx = line.indexOf('|');
        if (pipeIdx == -1) return;

        String header = line.substring(4, pipeIdx); // después de "SEQ:"
        String data = line.substring(pipeIdx + 1);

        // 1. Extraer cejas
        int ciIdx = header.indexOf("CI=");
        if (ciIdx != -1) {
            int ciEnd = header.indexOf(',', ciIdx);
            if (ciEnd == -1) ciEnd = header.length();
            float ci = header.substring(ciIdx + 3, ciEnd).toFloat();
            _eyebrowLeft.setTarget(ci);
        }

        int cdIdx = header.indexOf("CD=");
        if (cdIdx != -1) {
            int cdEnd = header.indexOf(',', cdIdx);
            if (cdEnd == -1) cdEnd = header.length();
            float cd = header.substring(cdIdx + 3, cdEnd).toFloat();
            _eyebrowRight.setTarget(cd);
        }

        // 2. Extraer trayectoria de mandíbula
        _trajectoryLength = 0;
        int idx = 0;
        int dataLen = data.length();
        while (idx < dataLen && _trajectoryLength < MAX_TRAJECTORY_FRAMES) {
            int nextComma = data.indexOf(',', idx);
            if (nextComma == -1) nextComma = dataLen;

            String valStr = data.substring(idx, nextComma);
            valStr.trim();
            if (valStr.length() > 0) {
                float val = valStr.toFloat();
                _mouthTrajectory[_trajectoryLength++] = constrain(val, MOUTH_MIN_ANGLE, MOUTH_MAX_ANGLE);
            }
            idx = nextComma + 1;
        }

        if (_trajectoryLength > 0) {
            _currentFrameIndex = 0;
            _lastFrameTime = millis();
            _isPlayingTrajectory = true;
            _mouth.setTarget(_mouthTrajectory[0]);
            Serial.printf("[INFO] Timeline recibido: %u frames (~%.2fs de habla fluida)\n",
                          _trajectoryLength, (_trajectoryLength * FRAME_INTERVAL_MS) / 1000.0f);
        }
    }

    void parseDirectCommand(const String& line) {
        float prevM = _mouth.getTargetAngle();
        float prevCI = _eyebrowLeft.getTargetAngle();
        float prevCD = _eyebrowRight.getTargetAngle();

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

        if (abs(_mouth.getTargetAngle() - prevM) > 0.05f || 
            abs(_eyebrowLeft.getTargetAngle() - prevCI) > 0.05f || 
            abs(_eyebrowRight.getTargetAngle() - prevCD) > 0.05f) {
            Serial.printf("[SERVO-TARGET] M:%.1f (lim:%.0f-%.0f), CI:%.1f, CD:%.1f\n",
                          _mouth.getTargetAngle(), MOUTH_MIN_ANGLE, MOUTH_MAX_ANGLE,
                          _eyebrowLeft.getTargetAngle(), _eyebrowRight.getTargetAngle());
        }
    }
};
