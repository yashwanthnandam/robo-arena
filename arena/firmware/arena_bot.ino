// Robo Arena robot for an ESP32 DevKit. Runs the brain from robot.h (made by `arena export`) on real parts.
// Needs: Arduino ESP32 core 3.x and the "VL53L0X" library by Pololu. Board: "ESP32 Dev Module".
//
// Press the BOOT button: it waits 5 seconds (sumo rules), then fights for one round and stops.
// Open the serial monitor at 115200 to see every reading and decision as JSON lines.
// SAFETY: test with the wheels off the ground first. Unplug the battery to stop it for sure.
#include <Wire.h>
#include <VL53L0X.h>
#include "robot.h"
#include "brain.h"

const int START_BUTTON = 0;          // BOOT
const float EMPTY_VOLTS = 6.4;       // stop before the battery is damaged (3.2 V a cell)
const float DIVIDER = (47.0 + 10.0) / 10.0;
const float HIT_G = 1.2;             // a bump this hard counts as being hit (me.quiet_ms)
const float TURNING_DPS = 20;        // turning faster than this counts as moving (me.still_ms)
const int EDGE_WHITE_LEVEL = LOW;    // most TCRT5000 boards pull their output low over white

VL53L0X eyes[N_DISTANCE > 0 ? N_DISTANCE : 1];
volatile float eye_mm[N_DISTANCE > 0 ? N_DISTANCE : 1];
volatile uint32_t eye_at[N_DISTANCE > 0 ? N_DISTANCE : 1];
Brain brain;
Seen seen;
uint32_t started = 0, last_seen[N_SENSORS], moved_at = 0, hit_at = 0;
bool fighting = false;
float last_mm[N_SENSORS];

// ---- motors (DRV8833: one pin with PWM, the other low) ----
void motor(const int* pins, float v) {
  int duty = (int)(fabsf(v) * 1023);
  ledcWrite(pins[0], v > 0 ? duty : 0);
  ledcWrite(pins[1], v < 0 ? duty : 0);
}
void stop_motors() { motor(MOTOR_LEFT, 0); motor(MOTOR_RIGHT, 0); }

// ---- motion sensor (MPU-6050, read directly) ----
void imu_begin() {
  Wire.beginTransmission(0x68); Wire.write(0x6B); Wire.write(0); Wire.endTransmission();
}
bool imu_read(float* acc_g, float* gyro_dps) {
  Wire.beginTransmission(0x68); Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom(0x68, 14) != 14) return false;
  int16_t raw[7];
  for (int i = 0; i < 7; i++) raw[i] = (Wire.read() << 8) | Wire.read();
  for (int i = 0; i < 3; i++) { acc_g[i] = raw[i] / 16384.0f; gyro_dps[i] = raw[4 + i] / 131.0f; }
  return true;
}

// ---- distance sensors: read on the other core, so a slow sensor never holds up a tick ----
void eyes_task(void*) {
  for (;;) {
    for (int i = 0; i < N_DISTANCE; i++) {
      uint16_t mm = eyes[i].readRangeContinuousMillimeters();   // waits for this sensor's next reading (about 33 ms)
      if (!eyes[i].timeoutOccurred()) { eye_mm[i] = mm; eye_at[i] = millis(); }
    }
    vTaskDelay(1);
  }
}

void eyes_begin() {
  for (int i = 0; i < N_DISTANCE; i++) { pinMode(DISTANCE_XSHUT[i], OUTPUT); digitalWrite(DISTANCE_XSHUT[i], LOW); }
  delay(10);
  for (int i = 0; i < N_DISTANCE; i++) {   // wake them one by one and give each its own address
    digitalWrite(DISTANCE_XSHUT[i], HIGH); delay(10);
    eyes[i].setTimeout(100);
    if (!eyes[i].init()) Serial.printf("{\"problem\":\"distance sensor %d not found\"}\n", i);
    eyes[i].setAddress(0x30 + i);
    eyes[i].setMeasurementTimingBudget(33000);
    eyes[i].startContinuous();
    eye_mm[i] = 9999; eye_at[i] = 0;
  }
  if (N_DISTANCE) xTaskCreatePinnedToCore(eyes_task, "eyes", 4096, nullptr, 1, nullptr, 0);
}

float battery_volts() { return analogReadMilliVolts(BATTERY_ADC) / 1000.0f * DIVIDER; }

void setup() {
  Serial.begin(115200);
  pinMode(START_BUTTON, INPUT_PULLUP);
  for (int i = 0; i < 2; i++) { ledcAttach(MOTOR_LEFT[i], 20000, 10); ledcAttach(MOTOR_RIGHT[i], 20000, 10); }
  stop_motors();
  for (int i = 0; i < N_EDGE; i++) pinMode(EDGE_PINS[i], INPUT);
  Wire.begin(I2C_SDA, I2C_SCL, 400000);
  imu_begin();
  eyes_begin();
  Serial.printf("{\"robot\":\"%s\",\"battery_volts\":%.2f,\"ready\":\"press BOOT to start\"}\n", ROBOT_NAME, battery_volts());
}

void read_senses(uint32_t now) {
  uint32_t t = now - started;
  int d = 0, e = 0;
  bool changed = false;
  for (int i = 0; i < N_SENSORS; i++) {
    const SensorKeys& n = SENSOR_KEYS[i];
    bool hit;
    if (n.kind == DISTANCE) {
      float mm = eye_mm[d];
      bool fresh = now - eye_at[d] < 200;
      hit = fresh && mm <= RANGE_MM;
      seen.v[n.mm] = hit ? mm : 9999; seen.v[n.sees] = hit;
      if (fabsf(seen.v[n.mm] - last_mm[i]) > 15) changed = true;
      last_mm[i] = seen.v[n.mm];
      d++;
    } else {
      hit = digitalRead(EDGE_PINS[e++]) == EDGE_WHITE_LEVEL;
      seen.v[n.white] = hit;
    }
    if (hit) last_seen[i] = t + 1;   // 0 means never
    seen.v[n.ago] = last_seen[i] ? t - (last_seen[i] - 1) : 99999;
  }
  float a[3] = {0, 0, 1}, g[3] = {0, 0, 0};
  imu_read(a, g);
  float side = sqrtf(a[0] * a[0] + a[1] * a[1]);
  if (side > HIT_G) hit_at = t;
  if (fabsf(g[2]) > TURNING_DPS || side > 0.15 || changed) moved_at = t;   // only roughly what the arena means by moving
  seen.v[K_HEALTH] = 100;   // a real robot can't measure its own damage
  seen.v[K_FLIPPED] = a[2] < 0;
  seen.v[K_STILL] = t - moved_at;
  seen.v[K_QUIET] = t - hit_at;
  seen.v[K_TIME] = t;
#ifdef K_WEAPON_READY
  seen.v[K_WEAPON_READY] = 0;   // real robots built from an export push only
#endif
}

void loop() {
  static uint32_t next = 0;
  uint32_t now = millis();
  if (!fighting) {
    stop_motors();
    if (digitalRead(START_BUTTON) == LOW) {
      Serial.println("{\"starting_in_ms\":5000}");
      delay(5000);
      brain = Brain();
      started = next = millis(); moved_at = hit_at = 0;
      for (int i = 0; i < N_SENSORS; i++) { last_seen[i] = 0; last_mm[i] = 9999; }
      fighting = true;
    }
    return;
  }
  if ((int32_t)(now - next) < 0) return;
  next += TICK_MS;
  float volts = battery_volts();
  if (now - started >= ROUND_MS || volts < EMPTY_VOLTS) {
    stop_motors(); fighting = false;
    Serial.printf("{\"round_over\":true,\"battery_volts\":%.2f}\n", volts);
    return;
  }
  read_senses(now);
  float left, right;
  brain.act(seen, left, right);
  float k = seen.v[K_FLIPPED] ? -1 : 1;   // upside down, the wheels must turn the other way
  motor(MOTOR_LEFT, left * k * LEFT_SIGN);
  motor(MOTOR_RIGHT, right * k * RIGHT_SIGN);
  Serial.printf("{\"t\":%lu,\"v\":%.2f,\"seen\":[", (unsigned long)(now - started), volts);
  for (int i = 0; i < N_KEYS; i++) Serial.printf(i ? ",%.0f" : "%.0f", seen.v[i]);
  Serial.printf("],\"do\":[%.2f,%.2f]}\n", left, right);
}
