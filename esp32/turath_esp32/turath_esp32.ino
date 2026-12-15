/*
 * تراث - ESP32
 * ------------
 * الباي هو العقل، والـESP32 هو "المخ" بتاع الحركة: بيشغّل الموتورات
 * (2 × BTS7960)، بيقرا 3 حساسات HC-SR04، وبيعد نبضات الإنكودر،
 * وبيبعت كل ده للباي على سطر واحد كل 100 مللي ثانية.
 *
 * البروتوكول (نص عادي، سطر لكل أمر، آخر السطر \n):
 *   PING                 -> OK PONG turath-esp32 1
 *   M <left> <right>     -> OK M          (نسبة -100..100)
 *   STOP                 -> OK STOP
 *   SERVO <pan> <tilt>   -> OK SERVO      (0..180)
 *   US                   -> OK US <f> <l> <r>
 *   ENC                  -> OK ENC <e0> <e1> <e2> <e3>
 *   RESETENC             -> OK RESETENC
 *   الباي بيستقبل:  T <us_f> <us_l> <us_r> <e0> <e1> <e2> <e3>
 *
 * أمان: لو الباي مابعتش أمر موتور خلال 1.5 ثانية، الموتورات بتقف لوحدها.
 *
 * التوصيلات في docs/WIRING.md
 */

#include <Arduino.h>

#define FW_VERSION "1"

// ============================ الموتورات ============================
// كل BTS7960 بيشغّل ناحية كاملة (موتورين على التوازي)
const int L_RPWM = 25;
const int L_LPWM = 26;
const int L_EN   = 32;
const int R_RPWM = 27;
const int R_LPWM = 33;
const int R_EN   = 4;

const int PWM_FREQ = 20000;  // 20 كيلو هرتز - صامت للموتورات
const int PWM_RES  = 8;      // 0..255
const int L_CH_R = 0, L_CH_L = 1, R_CH_R = 2, R_CH_L = 3;

// ============================ الإنكودر ============================
// قناة A لكل موتور. محتاج مقاومة 10 كيلو لـ3.3 فولت لو الإنكودر open-collector
const int ENC_PINS[4] = {34, 35, 36, 39};
volatile long encCounts[4] = {0, 0, 0, 0};

void IRAM_ATTR enc0() { encCounts[0]++; }
void IRAM_ATTR enc1() { encCounts[1]++; }
void IRAM_ATTR enc2() { encCounts[2]++; }
void IRAM_ATTR enc3() { encCounts[3]++; }

// ============================ الإلتراسونيك ============================
// الإيكو 5 فولت - لازم مقاومة 1k/2k قبل البين
const int US_TRIG[3] = {13, 14, 23};
const int US_ECHO[3] = {18, 19, 21};
const char* US_NAME[3] = {"front", "left", "right"};
float usCm[3] = {0, 0, 0};

// ============================ السيرفو (اختياري) ============================
// لو السيرفو على الباي، خليها 0. لو على الـESP32، خليها 1.
#define ENABLE_SERVOS 1
const int PAN_PIN  = 22;
const int TILT_PIN = 15;

// ============================ عام ============================
const unsigned long CMD_TIMEOUT_MS = 1500;   // حارس الأمان
const unsigned long TELEMETRY_MS   = 100;
unsigned long lastCmdMs = 0;
unsigned long lastTelemetryMs = 0;
int currentLeft = 0;
int currentRight = 0;
String rxLine = "";

// ============================ إعداد ============================
void setupPwm(int channel, int pin) {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttach(pin, PWM_FREQ, PWM_RES);
#else
  ledcSetup(channel, PWM_FREQ, PWM_RES);
  ledcAttachPin(pin, channel);
#endif
}

void writePwm(int channel, int pin, int value) {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWrite(pin, value);
#else
  ledcWrite(channel, value);
#endif
}

void setup() {
  Serial.begin(115200);

  pinMode(L_EN, OUTPUT);
  pinMode(R_EN, OUTPUT);
  digitalWrite(L_EN, HIGH);
  digitalWrite(R_EN, HIGH);

  setupPwm(L_CH_R, L_RPWM);
  setupPwm(L_CH_L, L_LPWM);
  setupPwm(R_CH_R, R_RPWM);
  setupPwm(R_CH_L, R_LPWM);
  stopMotors();

  for (int i = 0; i < 3; i++) {
    pinMode(US_TRIG[i], OUTPUT);
    digitalWrite(US_TRIG[i], LOW);
    pinMode(US_ECHO[i], INPUT);
  }

  for (int i = 0; i < 4; i++) {
    pinMode(ENC_PINS[i], INPUT);  // بيدات الإدخال فقط، محتاجة مقاومة سحب خارجية
  }
  attachInterrupt(digitalPinToInterrupt(ENC_PINS[0]), enc0, RISING);
  attachInterrupt(digitalPinToInterrupt(ENC_PINS[1]), enc1, RISING);
  attachInterrupt(digitalPinToInterrupt(ENC_PINS[2]), enc2, RISING);
  attachInterrupt(digitalPinToInterrupt(ENC_PINS[3]), enc3, RISING);

#if ENABLE_SERVOS
  setupPwm(4, PAN_PIN);
  setupPwm(5, TILT_PIN);
  setServo(90, 90);
#endif

  lastCmdMs = millis();
  Serial.println("OK BOOT turath-esp32 " FW_VERSION);
}

// ============================ الموتورات ============================
void applyMotor(int chR, int chL, int pinR, int pinL, int value) {
  // value من -100 لـ100
  value = constrain(value, -100, 100);
  int duty = map(abs(value), 0, 100, 0, 255);
  if (value >= 0) {
    writePwm(chR, pinR, duty);
    writePwm(chL, pinL, 0);
  } else {
    writePwm(chR, pinR, 0);
    writePwm(chL, pinL, duty);
  }
}

void setMotors(int left, int right) {
  currentLeft = constrain(left, -100, 100);
  currentRight = constrain(right, -100, 100);
  applyMotor(L_CH_R, L_CH_L, L_RPWM, L_LPWM, currentLeft);
  applyMotor(R_CH_R, R_CH_L, R_RPWM, R_LPWM, currentRight);
}

void stopMotors() {
  currentLeft = 0;
  currentRight = 0;
  writePwm(L_CH_R, L_RPWM, 0);
  writePwm(L_CH_L, L_LPWM, 0);
  writePwm(R_CH_R, R_RPWM, 0);
  writePwm(R_CH_L, R_LPWM, 0);
}

// ============================ السيرفو ============================
void setServo(int pan, int tilt) {
#if ENABLE_SERVOS
  pan = constrain(pan, 0, 180);
  tilt = constrain(tilt, 0, 180);
  // 50 هرتز على 8 بت: 0 درجة ~ 6، 180 درجة ~ 32
  int panDuty = map(pan, 0, 180, 6, 32);
  int tiltDuty = map(tilt, 0, 180, 6, 32);
  writePwm(4, PAN_PIN, panDuty);
  writePwm(5, TILT_PIN, tiltDuty);
#endif
}

// ============================ الإلتراسونيك ============================
float readDistanceCm(int index) {
  digitalWrite(US_TRIG[index], LOW);
  delayMicroseconds(2);
  digitalWrite(US_TRIG[index], HIGH);
  delayMicroseconds(10);
  digitalWrite(US_TRIG[index], LOW);
  unsigned long duration = pulseIn(US_ECHO[index], HIGH, 25000);  // 25 مللي = ~4 متر
  if (duration == 0) return 0;
  float cm = duration / 58.0;
  if (cm < 2 || cm > 400) return 0;
  return cm;
}

void readAllDistances() {
  for (int i = 0; i < 3; i++) {
    usCm[i] = readDistanceCm(i);
    delay(5);
  }
}

// ============================ الأوامر ============================
void handleCommand(String line) {
  line.trim();
  if (line.length() == 0) return;

  if (line.startsWith("PING")) {
    Serial.println("OK PONG turath-esp32 " FW_VERSION);
    return;
  }

  if (line.startsWith("M ")) {
    int space = line.indexOf(' ', 2);
    int left = line.substring(2, space).toInt();
    int right = line.substring(space + 1).toInt();
    setMotors(left, right);
    lastCmdMs = millis();
    Serial.println("OK M");
    return;
  }

  if (line.startsWith("STOP")) {
    stopMotors();
    lastCmdMs = millis();
    Serial.println("OK STOP");
    return;
  }

  if (line.startsWith("SERVO")) {
    int space = line.indexOf(' ', 6);
    int pan = line.substring(6, space).toInt();
    int tilt = line.substring(space + 1).toInt();
    setServo(pan, tilt);
    Serial.println(ENABLE_SERVOS ? "OK SERVO" : "ERR servos-off");
    return;
  }

  if (line.startsWith("US")) {
    readAllDistances();
    Serial.print("OK US ");
    Serial.print(usCm[0], 1); Serial.print(' ');
    Serial.print(usCm[1], 1); Serial.print(' ');
    Serial.println(usCm[2], 1);
    return;
  }

  if (line.startsWith("ENC")) {
    Serial.print("OK ENC ");
    for (int i = 0; i < 4; i++) {
      Serial.print(encCounts[i]);
      if (i < 3) Serial.print(' ');
    }
    Serial.println();
    return;
  }

  if (line.startsWith("RESETENC")) {
    for (int i = 0; i < 4; i++) encCounts[i] = 0;
    Serial.println("OK RESETENC");
    return;
  }

  Serial.print("ERR unknown ");
  Serial.println(line);
}

void sendTelemetry() {
  // نقرا حساس واحد كل دورة عشان اللوب يفضل سريع في قراءة الأوامر
  static int sensorIndex = 0;
  usCm[sensorIndex] = readDistanceCm(sensorIndex);
  sensorIndex = (sensorIndex + 1) % 3;

  Serial.print("T ");
  Serial.print(usCm[0], 1); Serial.print(' ');
  Serial.print(usCm[1], 1); Serial.print(' ');
  Serial.print(usCm[2], 1); Serial.print(' ');
  Serial.print(encCounts[0]); Serial.print(' ');
  Serial.print(encCounts[1]); Serial.print(' ');
  Serial.print(encCounts[2]); Serial.print(' ');
  Serial.println(encCounts[3]);
}

// ============================ اللوب ============================
void loop() {
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      handleCommand(rxLine);
      rxLine = "";
    } else if (rxLine.length() < 96) {
      rxLine += c;
    }
  }

  unsigned long now = millis();

  // حارس الأمان: لو الباي سكت، وقّف
  if ((now - lastCmdMs) > CMD_TIMEOUT_MS && (currentLeft != 0 || currentRight != 0)) {
    stopMotors();
  }

  if (now - lastTelemetryMs >= TELEMETRY_MS) {
    lastTelemetryMs = now;
    sendTelemetry();
  }
}
