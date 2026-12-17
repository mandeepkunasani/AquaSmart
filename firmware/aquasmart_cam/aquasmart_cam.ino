/*
 * AquaSmart ESP32-CAM (AI-Thinker) — uploads a JPEG snapshot every SNAPSHOT_INTERVAL_MS to
 *   POST {SERVER}/api/device/{DEVICE_UID}/snapshot   (multipart, header X-Device-Key)
 * Live MJPEG streaming on the LAN can be added with the esp32-camera example web server; set the
 * camera's stream URL in AquaSmart (Camera Management). STATUS: prototype, not validated on hardware.
 * Use HTTPS (WiFiClientSecure + server CA) in production.
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include "esp_camera.h"
#include "config.h"
#define SERVER_URL "http://192.168.1.10:8000"
#define SNAPSHOT_INTERVAL_MS (5UL * 60 * 1000)

void initCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0; c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = 5; c.pin_d1 = 18; c.pin_d2 = 19; c.pin_d3 = 21; c.pin_d4 = 36; c.pin_d5 = 39; c.pin_d6 = 34; c.pin_d7 = 35;
  c.pin_xclk = 0; c.pin_pclk = 22; c.pin_vsync = 25; c.pin_href = 23; c.pin_sccb_sda = 26; c.pin_sccb_scl = 27;
  c.pin_pwdn = 32; c.pin_reset = -1; c.xclk_freq_hz = 20000000; c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_SVGA; c.jpeg_quality = 12; c.fb_count = 1;
  if (esp_camera_init(&c) != ESP_OK) { Serial.println("camera init failed"); delay(5000); ESP.restart(); }
}

void upload() {
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) return;
  HTTPClient http;
  String boundary = "AquaSmartBoundary";
  http.begin(String(SERVER_URL) + "/api/device/" + DEVICE_UID + "/snapshot");
  http.addHeader("X-Device-Key", DEVICE_KEY);
  http.addHeader("Content-Type", "multipart/form-data; boundary=" + boundary);
  String head = "--" + boundary + "\r\nContent-Disposition: form-data; name=\"file\"; filename=\"snap.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n";
  String tail = "\r\n--" + boundary + "--\r\n";
  size_t len = head.length() + fb->len + tail.length();
  uint8_t* body = (uint8_t*)ps_malloc(len);
  if (body) {
    memcpy(body, head.c_str(), head.length()); memcpy(body + head.length(), fb->buf, fb->len);
    memcpy(body + head.length() + fb->len, tail.c_str(), tail.length());
    int code = http.POST(body, len);
    Serial.printf("snapshot upload: %d\n", code);
    free(body);
  }
  http.end();
  esp_camera_fb_return(fb);
}

void setup() { Serial.begin(115200); initCamera(); WiFi.begin(WIFI_SSID, WIFI_PASSWORD); }
void loop() {
  static unsigned long last = 0;
  if (WiFi.status() == WL_CONNECTED && (millis() - last > SNAPSHOT_INTERVAL_MS || last == 0)) { last = millis(); upload(); }
  delay(1000);
}
