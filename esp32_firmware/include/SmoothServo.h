#pragma once
#include <Arduino.h>
#include <ESP32Servo.h>

class SmoothServo {
public:
    SmoothServo() 
        : _pin(-1), _minAngle(0.0f), _maxAngle(180.0f), _neutralAngle(0.0f),
          _inverted(false), _speedStep(2.0f), _currentAngle(0.0f),
          _targetAngle(0.0f), _isAttached(false) {}

    bool attach(int pin, int minPulseUs, int maxPulseUs, 
                float minAngle, float maxAngle, float neutralAngle, 
                bool inverted, float speedStep) {
        _pin = pin;
        _minAngle = minAngle;
        _maxAngle = maxAngle;
        _neutralAngle = constrain(neutralAngle, minAngle, maxAngle);
        _inverted = inverted;
        _speedStep = max(0.1f, speedStep);
        _currentAngle = _neutralAngle;
        _targetAngle = _neutralAngle;

        _servo.setPeriodHertz(50);
        int channel = _servo.attach(_pin, minPulseUs, maxPulseUs);
        if (channel < 0) {
            Serial.printf("[ERROR] Falla al asignar canal PWM al pin GPIO %d\n", _pin);
            _isAttached = false;
            return false;
        }

        _isAttached = true;
        writeHardware(_neutralAngle);
        return true;
    }

    void setTarget(float angle) {
        _targetAngle = constrain(angle, _minAngle, _maxAngle);
    }

    void snapTo(float angle) {
        _targetAngle = constrain(angle, _minAngle, _maxAngle);
        _currentAngle = _targetAngle;
        writeHardware(_currentAngle);
    }

    void toNeutral() {
        setTarget(_neutralAngle);
    }

    void update() {
        if (!_isAttached) return;

        if (abs(_targetAngle - _currentAngle) > 0.05f) {
            if (_currentAngle < _targetAngle) {
                _currentAngle += _speedStep;
                if (_currentAngle > _targetAngle) _currentAngle = _targetAngle;
            } else {
                _currentAngle -= _speedStep;
                if (_currentAngle < _targetAngle) _currentAngle = _targetAngle;
            }
            writeHardware(_currentAngle);
        }
    }

    float getCurrentAngle() const { return _currentAngle; }
    float getTargetAngle()  const { return _targetAngle; }
    bool isAttached()       const { return _isAttached; }

private:
    Servo _servo;
    int _pin;
    float _minAngle;
    float _maxAngle;
    float _neutralAngle;
    bool _inverted;
    float _speedStep;
    float _currentAngle;
    float _targetAngle;
    bool _isAttached;

    void writeHardware(float angle) {
        float physicalAngle = _inverted ? (_maxAngle - (angle - _minAngle)) : angle;
        _servo.write(static_cast<int>(round(physicalAngle)));
    }
};
