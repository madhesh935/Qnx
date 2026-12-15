// Blink the Uno's on-board LED (pin 13) and report over USB serial, so the board itself shows it is running.
void setup() {
  pinMode(LED_BUILTIN, OUTPUT);   // Set the onboard LED pin as an output
  Serial.begin(9600);
  Serial.println("PocketLink blink: started");
}

void loop() {
  digitalWrite(LED_BUILTIN, HIGH);  // Turn the LED on
  Serial.println("LED ON");
  delay(1000);                      // Wait 1 second
  digitalWrite(LED_BUILTIN, LOW);   // Turn the LED off
  Serial.println("LED OFF");
  delay(1000);                      // Wait 1 second
}
