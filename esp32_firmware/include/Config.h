#pragma once
#include <Arduino.h>

// ==========================================
// ASIGNACIÓN DE PINES GPIO (SHIELD EXPANSOR)
// ==========================================
constexpr int PIN_SERVO_MOUTH         = 21; // Mandíbula
constexpr int PIN_SERVO_EYEBROW_LEFT  = 18; // Ceja izquierda
constexpr int PIN_SERVO_EYEBROW_RIGHT = 19; // Ceja derecha
constexpr int PIN_SERVO_NECK          = 22; // Cuello (Reserva futura)
constexpr int PIN_LEDS_EYES           = 23; // LEDs RGB / Neopixel (Reserva futura)

// Flags de activación para hardware pendiente
constexpr bool ENABLE_NECK_SERVO = false;
constexpr bool ENABLE_EYE_LEDS   = false;
constexpr bool ENABLE_WIFI       = false; // Desactivado para modo cable (evita picos de corriente y brownouts)
constexpr bool DISABLE_WIFI_ON_SERIAL = true; // Si entra tráfico por USB, apaga la antena Wi-Fi de inmediato

// ==========================================
// PARÁMETROS DEL MICROSERVO SF006C
// ==========================================
// Rango de pulso seguro en microsegundos (1000us - 2000us estándar de la industria)
constexpr int SERVO_MIN_PULSE_US = 1000;
constexpr int SERVO_MAX_PULSE_US = 2000;

// Límites mecánicos (grados) para evitar forzar engranes
constexpr float MOUTH_MIN_ANGLE     = 50.0f;
constexpr float MOUTH_MAX_ANGLE     = 95.0f;  // Límite físico absoluto
constexpr float MOUTH_NEUTRAL_ANGLE = 50.0f;  // Reposo / boca cerrada

constexpr float EYEBROW_MIN_ANGLE           = 0.0f;   // Rango completo de microservo (0-180)
constexpr float EYEBROW_MAX_ANGLE           = 180.0f;  // Rango completo de microservo (0-180)
constexpr float EYEBROW_LEFT_NEUTRAL_ANGLE  = 100.0f; // Centro físico ceja izquierda
constexpr float EYEBROW_RIGHT_NEUTRAL_ANGLE = 85.0f;  // Centro físico ceja derecha

constexpr float NECK_MIN_ANGLE     = 0.0f;
constexpr float NECK_MAX_ANGLE     = 180.0f;
constexpr float NECK_NEUTRAL_ANGLE = 90.0f;

// Inversión lógica de cuernos (cambia a true si el movimiento quedó al revés)
constexpr bool MOUTH_INVERTED         = false;
constexpr bool EYEBROW_LEFT_INVERTED  = false;  // Ceja izquierda invertida por orientación mecánica
constexpr bool EYEBROW_RIGHT_INVERTED = true;  // Ceja derecha espejada mecánicamente
constexpr bool NECK_INVERTED          = false;

// ==========================================
// DINÁMICA DE MOVIMIENTO Y TIMERS
// ==========================================
constexpr unsigned long LOOP_TICK_MS        = 20;    // 50 Hz de tasa de refresco
constexpr unsigned long FAILSAFE_TIMEOUT_MS = 2000;  // 2 segundos sin señal -> neutral

// Grados máximos de avance por cada tick de 20ms (mayor = más rápido, menor = más suave)
constexpr float MOUTH_SPEED_STEP   = 4.5f; // Mandíbula debe responder rápido para lip-sync
constexpr float EYEBROW_SPEED_STEP = 2.5f; // Cejas se mueven con mayor suavidad
constexpr float NECK_SPEED_STEP    = 1.5f;

// ==========================================
// PRESETS DE EXPRESIONES FACIALES
// ==========================================
struct FacialExpression {
    const char* name;
    float mouth;
    float eyebrowLeft;
    float eyebrowRight;
};

const FacialExpression PRESET_EXPRESSIONS[] = {
    {"neutral",     50.0f, 100.0f,  85.0f},
    {"feliz",       55.0f, 115.0f, 105.0f},
    {"triste",      50.0f,  90.0f,  77.0f},
    {"enojado",     50.0f,  82.0f,  72.0f},
    {"sorprendido", 88.0f, 135.0f, 133.0f}
};
constexpr size_t NUM_EXPRESSIONS = sizeof(PRESET_EXPRESSIONS) / sizeof(PRESET_EXPRESSIONS[0]);
