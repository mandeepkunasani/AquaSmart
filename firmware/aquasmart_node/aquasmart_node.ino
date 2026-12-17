/*
 * AquaSmart sensor + aerator controller node (ESP32, Arduino framework)
 *
 * SAFETY: the aerator decision runs HERE, locally, every second. It does not need Wi-Fi, MQTT,
 * the AquaSmart server or any ML model. The server can send ON/OFF commands (manual mode,
 * predictive starts), but the local rules always win for safety:
 *   - valid DO < DO_CRITICAL or < DO_ON_THRESHOLD  -> relay ON
 *   - no valid DO reading for SENSOR_STALE_MS       -> relay ON (fail-safe)
 *   - OFF only when DO >= DO_OFF_THRESHOLD and MIN_RUNTIME elapsed; MAX_RUNTIME rest only if DO safe
 *   - a server "off" command is IGNORED while DO is below the ON threshold
 * Telemetry is buffered in RAM (ring buffer) while offline and replayed on reconnect.
 *
 * Libraries: PubSubClient, ArduinoJson (v7), OneWire, DallasTemperature.
 * Calibrate the analog probe conversions below for YOUR sensors (values here are placeholders).
 * STATUS: written for the prototype; not yet flashed/validated on hardware.
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <time.h>
#include "config.h"

WiFiClient net;
PubSubClient mqtt(net);
OneWire oneWire(PIN_ONEWIRE_TEMP);
DallasTemperature tempSensor(&oneWire);

struct Reading { time_t ts; float doMgL, ph, temp, turb; char status[14]; };
const int BUF = 240;                 // ~4 h at 1 reading/min
Reading ring[BUF]; int head = 0, count = 0;

bool aeratorOn = false;
bool manualMode = false;             // set by server command "manual"
unsigned long sessionStart = 0, lastOff = 0, lastValidDo = 0, lastSample = 0, lastBeat = 0;
float lastDo = NAN;
String topicBase = String("aquasmart/") + DEVICE_UID;

void setRelay(bool on, const char* why) {
  if (on == aeratorOn) return;
  aeratorOn = on;
  digitalWrite(PIN_RELAY_AERATOR, (on == RELAY_ACTIVE_HIGH) ? HIGH : LOW);
  if (on) sessionStart = millis(); else lastOff = millis();
  Serial.printf("[aerator] %s (%s) DO=%.2f\n", on ? "ON" : "OFF", why, lastDo);
}

// ---------- sensors (placeholder calibrations — replace with your probe's curve) ----------
float readDO()   { int raw = analogRead(PIN_DO_ADC);  if (raw < 5 || raw > 4090) return NAN; return raw * (3.3f / 4095.0f) * 6.0f; }
float readPH()   { int raw = analogRead(PIN_PH_ADC);  if (raw < 5 || raw > 4090) return NAN; float v = raw * 3.3f / 4095.0f; return 7.0f + (2.5f - v) / 0.18f; }
float readTurb() { int raw = analogRead(PIN_TURB_ADC); float v = raw * 3.3f / 4095.0f; return max(0.0f, (2.5f - v) * 400.0f); }
float readTemp() { tempSensor.requestTemperatures(); float t = tempSensor.getTempCByIndex(0); return (t < -50 || t > 80) ? NAN : t; }

void localSafety() {
  unsigned long now = millis();
  bool doValid = !isnan(lastDo) && (now - lastValidDo) < SENSOR_STALE_MS;
  unsigned long runMs = aeratorOn ? now - sessionStart : 0;
  if (!doValid) { setRelay(true, "sensor_fallback"); return; }        // fail-safe
  if (lastDo < DO_CRITICAL) { setRelay(true, "emergency"); return; }
  if (lastDo < DO_ON_THRESHOLD) { setRelay(true, "auto_do"); return; }
  if (manualMode) return;                                              // DO is safe: respect manual choice
  if (aeratorOn && runMs >= MAX_RUNTIME_MS && lastDo >= DO_CRITICAL + 0.5f) { setRelay(false, "max_runtime"); return; }
  if (aeratorOn && runMs >= MIN_RUNTIME_MS && lastDo >= DO_OFF_THRESHOLD) setRelay(false, "do_recovered");
}

void publishReading(const Reading& r, bool buffered) {
  JsonDocument doc;
  doc["key"] = DEVICE_KEY; doc["tank"] = TANK_CODE; doc["buffered"] = buffered; doc["sensor_status"] = r.status;
  char ts[32]; struct tm t; gmtime_r(&r.ts, &t); strftime(ts, sizeof ts, "%Y-%m-%dT%H:%M:%S+00:00", &t); doc["ts"] = ts;
  JsonObject v = doc["values"].to<JsonObject>();
  if (!isnan(r.doMgL)) v["dissolved_oxygen"] = r.doMgL;
  if (!isnan(r.ph)) v["ph"] = r.ph;
  if (!isnan(r.temp)) v["temperature"] = r.temp;
  if (!isnan(r.turb)) v["turbidity"] = r.turb;
  doc["rssi"] = WiFi.RSSI();
  char out[512]; size_t n = serializeJson(doc, out);
  mqtt.publish((topicBase + "/telemetry").c_str(), (uint8_t*)out, n, false);
}

void flushBuffer() {
  while (count > 0 && mqtt.connected()) {
    int idx = (head - count + BUF) % BUF;
    publishReading(ring[idx], true);
    count--; mqtt.loop(); delay(20);
  }
}

void sample() {
  Reading r; r.ts = time(nullptr);
  r.doMgL = readDO(); r.ph = readPH(); r.temp = readTemp(); r.turb = readTurb();
  strcpy(r.status, isnan(r.doMgL) ? "Missing_Data" : "Normal");
  if (!isnan(r.doMgL)) { lastDo = r.doMgL; lastValidDo = millis(); }
  if (mqtt.connected() && r.ts > 1700000000) publishReading(r, false);
  else if (r.ts > 1700000000) { ring[head] = r; head = (head + 1) % BUF; if (count < BUF) count++; }   // offline buffer
}

void heartbeat() {
  JsonDocument doc;
  doc["key"] = DEVICE_KEY; doc["fw"] = "1.0.0"; doc["rssi"] = WiFi.RSSI();
  doc["aerators"][AERATOR_CODE] = aeratorOn ? "on" : "off";      // server reconciles local decisions
  char out[256]; size_t n = serializeJson(doc, out);
  mqtt.publish((topicBase + "/heartbeat").c_str(), (uint8_t*)out, n, false);
}

void onCommand(char* topic, byte* payload, unsigned int len) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, len)) return;
  const char* action = doc["action"] | ""; const char* id = doc["command_id"] | ""; const char* trig = doc["trigger"] | "";
  if (strcmp(trig, "manual") == 0 || strcmp(trig, "manual_emergency") == 0) manualMode = true;
  if (strcmp(action, "on") == 0) setRelay(true, "server");
  else if (strcmp(action, "off") == 0) {
    bool safe = !isnan(lastDo) && lastDo >= DO_ON_THRESHOLD && (millis() - lastValidDo) < SENSOR_STALE_MS;
    if (safe) setRelay(false, "server"); else Serial.println("[aerator] OFF command refused: DO not safe");
  }
  JsonDocument ack; ack["key"] = DEVICE_KEY; ack["command_id"] = id; ack["state"] = aeratorOn ? "on" : "off";
  char out[200]; size_t n = serializeJson(ack, out);
  mqtt.publish((topicBase + "/ack").c_str(), (uint8_t*)out, n, false);
}

void ensureConnected() {
  static unsigned long lastTry = 0;
  if (WiFi.status() != WL_CONNECTED) { if (millis() - lastTry > 10000) { lastTry = millis(); WiFi.reconnect(); } return; }
  if (!mqtt.connected() && millis() - lastTry > 5000) {
    lastTry = millis();
    if (mqtt.connect(DEVICE_UID, MQTT_USER, MQTT_PASS)) { mqtt.subscribe((topicBase + "/cmd").c_str(), 1); heartbeat(); flushBuffer(); }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_RELAY_AERATOR, OUTPUT); setRelay(false, "boot");
  tempSensor.begin(); analogReadResolution(12);
  WiFi.mode(WIFI_STA); WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  configTime(0, 0, "pool.ntp.org", "time.google.com");
  mqtt.setServer(MQTT_HOST, MQTT_PORT); mqtt.setCallback(onCommand); mqtt.setBufferSize(1024);
}

void loop() {
  ensureConnected();
  mqtt.loop();
  unsigned long now = millis();
  if (now - lastSample >= 60000 || lastSample == 0) { lastSample = now; sample(); }
  if (now - lastBeat >= 30000) { lastBeat = now; if (mqtt.connected()) heartbeat(); }
  localSafety();                   // runs every loop, online or offline
  delay(1000);
}
