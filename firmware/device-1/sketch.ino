// ESP32 climate controller (Wokwi): publishes temperature/humidity over MQTT
// and switches the boiler, humidifier and dehumidifier on commands from the
// ingestion service. services/device-simulator runs the same logic in Python.
//
// Before running:
//   1. register device_id in the Telegram bot (EMQX only lets in registered ids);
//   2. set mqtt_server / mqtt_port from ./scripts/ngrok-url.sh.
//
// Topics: infra/<device_id>/telemetry (out), infra/<device_id>/control (in),
//         infra/<device_id>/availability ("online", or "offline" as Last Will).

#include <WiFi.h>
#include <PubSubClient.h>
#include <DHT.h>
#include <ArduinoJson.h>
#include <math.h>

// ---------------------------------------------------------------- settings
const char* ssid = "Wokwi-GUEST";
const char* wifi_password = "";
const char* mqtt_server = "5.tcp.eu.ngrok.io";   // ./scripts/ngrok-url.sh
const int mqtt_port = 23147;
const char* device_id = "device-indoor-01";      // = MQTT username, registered in the bot

#define USE_SIMULATED_CLIMATE 1   // 1: built-in room model, 0: read the DHT22

#define DHTPIN 15
#define DHTTYPE DHT22
#define BOILER_PIN 12
#define HUMIDIFIER_PIN 13
#define DEHUMIDIFIER_PIN 14

const unsigned long TELEMETRY_INTERVAL_MS = 4000;
const unsigned long WIFI_RETRY_MS = 10000;
const unsigned long MQTT_RETRY_MS = 5000;
const unsigned long DHT_READ_INTERVAL_MS = 2500;

// ---------------------------------------------------------------- state
DHT dht(DHTPIN, DHTTYPE);
WiFiClient espClient;
PubSubClient client(espClient);

char telemetry_topic[128];
char control_topic[128];
char availability_topic[128];

bool boilerOn = false;
bool humidifierOn = false;
bool dehumidifierOn = false;

float temperature = 20.0;
float humidity = 40.0;
bool readingValid = true;

unsigned long lastTelemetry = 0;
unsigned long lastWiFiAttempt = 0;
unsigned long lastMQTTAttempt = 0;
unsigned long lastDHTRead = 0;

// ---------------------------------------------------------------- actuators
void applyActuators() {
    digitalWrite(BOILER_PIN, boilerOn ? HIGH : LOW);
    digitalWrite(HUMIDIFIER_PIN, humidifierOn ? HIGH : LOW);
    digitalWrite(DEHUMIDIFIER_PIN, dehumidifierOn ? HIGH : LOW);
}

// Safety: without a connection nobody controls the actuators, so switch them off.
void disableActuators() {
    if (!boilerOn && !humidifierOn && !dehumidifierOn) return;
    boilerOn = humidifierOn = dehumidifierOn = false;
    applyActuators();
    Serial.println("[SAFETY] All actuators disabled");
}

// Command: {"boiler": bool, "humidifier": bool, "dehumidifier": bool}; missing
// fields keep their state. Humidifier and dehumidifier never run together.
void onControlMessage(char* topic, byte* payload, unsigned int length) {
    if (strcmp(topic, control_topic) != 0 || length == 0 || length > 256) return;

    JsonDocument doc;
    if (deserializeJson(doc, payload, length)) {
        Serial.println("[CONTROL] Invalid JSON, ignored");
        return;
    }
    bool newBoiler = doc["boiler"].is<bool>() ? doc["boiler"].as<bool>() : boilerOn;
    bool newHumidifier = doc["humidifier"].is<bool>() ? doc["humidifier"].as<bool>() : humidifierOn;
    bool newDehumidifier = doc["dehumidifier"].is<bool>() ? doc["dehumidifier"].as<bool>() : dehumidifierOn;
    if (newHumidifier && newDehumidifier) {
        Serial.println("[SAFETY] Humidifier and dehumidifier together rejected");
        return;
    }
    boilerOn = newBoiler;
    humidifierOn = newHumidifier;
    dehumidifierOn = newDehumidifier;
    applyActuators();
    Serial.printf("[CONTROL] Boiler: %d | Humidifier: %d | Dehumidifier: %d\n",
                  boilerOn, humidifierOn, dehumidifierOn);
}

// ---------------------------------------------------------------- climate
// Room model: the boiler heats, without it the room cools down to 18 C;
// humidity follows the humidifier/dehumidifier and dries down to 40 %.
void updateSimulatedClimate() {
    if (boilerOn) temperature += 0.2;
    else if (temperature > 18.0) temperature -= 0.05;

    if (humidifierOn) humidity += 1.0;
    else if (dehumidifierOn) humidity -= 1.0;
    else if (humidity > 40.0) humidity -= 0.1;

    temperature = constrain(temperature, 5.0, 45.0);
    humidity = constrain(humidity, 10.0, 95.0);
    readingValid = true;
}

void readDHT() {
    unsigned long now = millis();
    if (now - lastDHTRead < DHT_READ_INTERVAL_MS) return;
    lastDHTRead = now;

    float t = dht.readTemperature();
    float h = dht.readHumidity();
    readingValid = !isnan(t) && !isnan(h) && t >= -40.0 && t <= 80.0 && h >= 0.0 && h <= 100.0;
    if (!readingValid) {
        Serial.println("[DHT] Reading failed or out of range");
        return;
    }
    temperature = t;
    humidity = h;
}

// ---------------------------------------------------------------- network
void connectWiFi() {
    unsigned long now = millis();
    if (now - lastWiFiAttempt < WIFI_RETRY_MS) return;
    lastWiFiAttempt = now;
    Serial.printf("[WiFi] Connecting, status=%d\n", WiFi.status());
    WiFi.begin(ssid, wifi_password);
}

void connectMQTT() {
    // a random suffix: a reconnecting device must not collide with its old session
    String clientId = "ESP32-" + String(device_id) + "-" + String((uint32_t)esp_random(), HEX);
    Serial.printf("[MQTT] Connecting as %s\n", device_id);
    if (!client.connect(clientId.c_str(), device_id, "", availability_topic, 1, true, "offline")) {
        // state 5 = not authorized: the device is not registered in the bot
        Serial.printf("[MQTT] Connection failed, state=%d\n", client.state());
        return;
    }
    client.subscribe(control_topic, 1);
    client.publish(availability_topic, "online", true);
    Serial.println("[MQTT] Connected");
}

void publishTelemetry() {
#if USE_SIMULATED_CLIMATE
    updateSimulatedClimate();
#else
    readDHT();
#endif
    if (!readingValid) return;

    JsonDocument doc;
    doc["device_id"] = device_id;
    doc["temperature"] = round(temperature * 100.0) / 100.0;
    doc["humidity"] = round(humidity * 100.0) / 100.0;
    doc["boiler"] = boilerOn;
    doc["humidifier"] = humidifierOn;
    doc["dehumidifier"] = dehumidifierOn;
    doc["online"] = true;

    char payload[256];
    size_t length = serializeJson(doc, payload, sizeof(payload));
    if (length == 0 || length >= sizeof(payload)) return;
    if (client.publish(telemetry_topic, payload)) {
        Serial.printf("[TELEMETRY] %.2f C, %.2f %%\n", temperature, humidity);
    } else {
        Serial.printf("[TELEMETRY] Publish failed, state=%d\n", client.state());
    }
}

// ---------------------------------------------------------------- main
void setup() {
    Serial.begin(115200);
    pinMode(BOILER_PIN, OUTPUT);
    pinMode(HUMIDIFIER_PIN, OUTPUT);
    pinMode(DEHUMIDIFIER_PIN, OUTPUT);
    applyActuators();
    dht.begin();

    snprintf(telemetry_topic, sizeof(telemetry_topic), "infra/%s/telemetry", device_id);
    snprintf(control_topic, sizeof(control_topic), "infra/%s/control", device_id);
    snprintf(availability_topic, sizeof(availability_topic), "infra/%s/availability", device_id);

    client.setServer(mqtt_server, mqtt_port);
    client.setCallback(onControlMessage);
    client.setBufferSize(512);
    client.setKeepAlive(30);
    client.setSocketTimeout(5);

    WiFi.mode(WIFI_STA);
    WiFi.begin(ssid, wifi_password);
    lastWiFiAttempt = millis();
}

void loop() {
    if (WiFi.status() != WL_CONNECTED) {
        disableActuators();
        connectWiFi();
    } else if (!client.connected()) {
        disableActuators();
        if (millis() - lastMQTTAttempt >= MQTT_RETRY_MS) {
            lastMQTTAttempt = millis();
            connectMQTT();
        }
    } else {
        client.loop();
        if (millis() - lastTelemetry >= TELEMETRY_INTERVAL_MS) {
            lastTelemetry = millis();
            publishTelemetry();
        }
    }
    delay(10);
}
