#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include "Config.h"
#include "Secrets.h"
#include "SkullController.h"

SkullController skull;
WiFiClient espClient;
PubSubClient mqttClient(espClient);

String inputBuffer = "";
unsigned long lastTickTime = 0;
unsigned long lastNetworkCheck = 0;
bool wifiActive = false;

void stopWiFi() {
    if (!wifiActive) return;
    Serial.println("[INFO] Trafico Serie detectado: apagando radio Wi-Fi para reducir calor y consumo.");
    mqttClient.disconnect();
    WiFi.disconnect(true);
    WiFi.mode(WIFI_OFF);
    wifiActive = false;
}

void startWiFi() {
    if (!ENABLE_WIFI || wifiActive) return;
    Serial.printf("[INFO] Iniciando conexion a Wi-Fi: '%s'...\n", WIFI_SSID);
    WiFi.mode(WIFI_STA);
    WiFi.setSleep(false); // APAGA ahorro de energía: ping cae de 150ms a ~2ms
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    wifiActive = true;
}

void onMqttMessage(char* topic, byte* payload, unsigned int length) {
    static char messageBuffer[2048];
    if (length >= sizeof(messageBuffer)) length = sizeof(messageBuffer) - 1;
    memcpy(messageBuffer, payload, length);
    messageBuffer[length] = '\0';

    skull.processLine(String(messageBuffer));
}

void maintainNetwork() {
    if (!ENABLE_WIFI || !wifiActive) return;
    unsigned long now = millis();
    if (now - lastNetworkCheck < 3000) return; // Comprobación cada 3s
    lastNetworkCheck = now;

    // 1. Diagnóstico de Wi-Fi
    if (WiFi.status() != WL_CONNECTED) {
        Serial.printf("[INFO] Wi-Fi: conectando a '%s' (status=%d)...\n", WIFI_SSID, WiFi.status());
        return;
    }

    static bool wifiAnnounced = false;
    if (!wifiAnnounced) {
        wifiAnnounced = true;
        Serial.print("[SUCCESS] Wi-Fi conectado exitosamente! IP asignada: ");
        Serial.println(WiFi.localIP());
    }

    // 2. Diagnóstico de MQTT
    if (!mqttClient.connected()) {
        Serial.printf("[INFO] Intentando conectar a Broker MQTT en %s:%d...\n", MQTT_SERVER, MQTT_PORT);
        if (mqttClient.connect("SkullRobotESP32")) {
            mqttClient.subscribe(MQTT_TOPIC);
            mqttClient.publish(MQTT_HEARTBEAT, "connected");
            Serial.println("[SUCCESS] Conectado a Broker MQTT y suscrito a topics.");
        } else {
            Serial.printf("[WARNING] Fallo conexion MQTT (rc=%d). Revisa que Mosquitto escuche en 0.0.0.0.\n", mqttClient.state());
        }
    } else {
        // Heartbeat cada 3 segundos
        mqttClient.publish(MQTT_HEARTBEAT, "alive");
    }
}

#include <esp_system.h>

void printResetReason() {
    esp_reset_reason_t reason = esp_reset_reason();
    Serial.print("[INFO] Motivo de inicio ESP32: ");
    switch (reason) {
        case ESP_RST_POWERON:   Serial.println("Power-on (Encendido normal o DTR Serial)"); break;
        case ESP_RST_BROWNOUT:  Serial.println("[ALERTA] BROWNOUT DETECTADO (Caida critica de voltaje en la linea de 5V)"); break;
        case ESP_RST_SW:        Serial.println("Software reset"); break;
        case ESP_RST_PANIC:     Serial.println("Crash / Panic de CPU"); break;
        case ESP_RST_INT_WDT:
        case ESP_RST_TASK_WDT:
        case ESP_RST_WDT:       Serial.println("Watchdog reset de CPU"); break;
        default:                Serial.printf("Codigo de reset: %d\n", static_cast<int>(reason)); break;
    }
}

void setup() {
    Serial.begin(115200);
    inputBuffer.reserve(2048);

    delay(500); // Pequeña espera para estabilización de fuentes
    Serial.println("\n[INFO] ========================================");
    Serial.println("[INFO]      SKULL ROBOT FIRMWARE (DUAL-MODE)  ");
    Serial.println("[INFO] ========================================");
    printResetReason();

    skull.init();

    // Conexión inicial a Wi-Fi (modo ultra-baja latencia para servos)
    if (ENABLE_WIFI) {
        startWiFi();
    } else {
        WiFi.mode(WIFI_OFF);
        Serial.println("[INFO] Wi-Fi deshabilitado en configuracion (modo cable frio).");
    }

    espClient.setNoDelay(true); // Desactiva algoritmo de Nagle: paquetes salen al instante
    mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
    mqttClient.setCallback(onMqttMessage);
    mqttClient.setBufferSize(2048); // Búfer ampliado para secuencias de animación

    lastTickTime = millis();
    lastNetworkCheck = millis();
}

void loop() {
    // 1. Mantenimiento de red Wi-Fi y MQTT sin bloquear servos
    maintainNetwork();
    if (mqttClient.connected()) {
        mqttClient.loop();
    }

    // 2. Lectura serie tradicional (cable USB) intacta
    while (Serial.available() > 0) {
        char c = static_cast<char>(Serial.read());
        if (c == '\n' || c == '\r') {
            if (inputBuffer.length() > 0) {
                if (DISABLE_WIFI_ON_SERIAL && wifiActive) {
                    stopWiFi();
                }
                skull.processLine(inputBuffer);
                inputBuffer = "";
            }
        } else {
            if (inputBuffer.length() < 2000) {
                inputBuffer += c;
            }
        }
    }

    // 3. Actualización de física a 50 Hz exactos
    unsigned long now = millis();
    if (now - lastTickTime >= LOOP_TICK_MS) {
        lastTickTime = now;
        skull.update();
    }
}

