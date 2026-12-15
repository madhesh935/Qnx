const int LED_PIN = 13;
const int SENSOR_PIN = A0;
unsigned long lastReport = 0;

void report(int value) {
  Serial.print("sensor=");
  Serial.println(value);
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  Serial.begin(9600);
}

void loop() {
  digitalWrite(LED_PIN, HIGH);
  delay(250);
  digitalWrite(LED_PIN, LOW);
  delay(250);
  if (millis() - lastReport > 1000) {
    report(analogRead(SENSOR_PIN));
    lastReport = millis();
  }
}
