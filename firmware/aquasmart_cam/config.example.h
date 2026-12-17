// Copy to config.h and fill in. NEVER commit config.h (it contains secrets).
#pragma once
#define WIFI_SSID        "your-wifi"
#define WIFI_PASSWORD    "your-password"
#define MQTT_HOST        "192.168.1.10"      // AquaSmart server / Mosquitto broker
#define MQTT_PORT        1883                // use 8883 + TLS in production
#define MQTT_USER        "aquasmart-device"
#define MQTT_PASS        "broker-password"
#define DEVICE_UID       "ESP32-FISH-01"      // must match the device registered in AquaSmart
#define DEVICE_KEY       "aqs_xxx"            // API key shown ONCE when registering the device
#define TANK_CODE        "FISH_TANK_01"
#define AERATOR_CODE     "AER_FISH_01"

// ---- Local safety profile (mirror the tank's species profile in AquaSmart) ----
#define DO_ON_THRESHOLD        4.5f   // mg/L  (shrimp: 5.0)
#define DO_OFF_THRESHOLD       6.0f   // mg/L  (shrimp: 6.5)
#define DO_CRITICAL            3.0f   // mg/L  (shrimp: 3.5)
#define MIN_RUNTIME_MS         (60UL * 60 * 1000)
#define MAX_RUNTIME_MS         (8UL * 60 * 60 * 1000)
#define MIN_OFF_MS             (30UL * 60 * 1000)
#define SENSOR_STALE_MS        (3UL * 60 * 1000)   // no valid DO for this long -> fail-safe ON

// ---- Pins ----
#define PIN_DO_ADC        34
#define PIN_PH_ADC        35
#define PIN_TURB_ADC      32
#define PIN_ONEWIRE_TEMP  4
#define PIN_RELAY_AERATOR 26
#define RELAY_ACTIVE_HIGH true
