#include <DHT.h>
#include <SoftwareSerial.h>

// DHT11 Temperature and Humidity Sensor
#define DHTPIN 2
#define DHTTYPE DHT11
DHT dht(DHTPIN, DHTTYPE);

// Ultrasonic Sensors
#define BED_TRIG 3
#define BED_ECHO 4

#define DOOR_TRIG 5
#define DOOR_ECHO 6

// Emergency Button
#define EMERGENCY_BUTTON 7

// Other Sensors
#define MQ2_PIN A0
#define SOUND_PIN A1

// Communication with ESP32
// Arduino RX = D10
// Arduino TX = D11
SoftwareSerial espSerial(10, 11);

// Function to measure distance
float readDistance(int trigPin, int echoPin) {

  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);

  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);

  digitalWrite(trigPin, LOW);

  long duration = pulseIn(echoPin, HIGH, 30000);

  if (duration == 0) {
    return -1;
  }

  float distance = duration * 0.0343 / 2;

  return distance;
}

void setup() {

  Serial.begin(9600);
  espSerial.begin(4800);

  dht.begin();

  pinMode(BED_TRIG, OUTPUT);
  pinMode(BED_ECHO, INPUT);

  pinMode(DOOR_TRIG, OUTPUT);
  pinMode(DOOR_ECHO, INPUT);

  pinMode(EMERGENCY_BUTTON, INPUT_PULLUP);

  Serial.println("Smart Patient Monitoring Started");
}

void loop() {

  // Read DHT11
  float temperature = dht.readTemperature();
  float humidity = dht.readHumidity();

  // Read Bed Ultrasonic Sensor
  float bedDistance = readDistance(BED_TRIG, BED_ECHO);
  delay(50);

  // Read Door Ultrasonic Sensor
  float doorDistance = readDistance(DOOR_TRIG, DOOR_ECHO);
  delay(50);

  // Read Gas Sensor
  int gasLevel = analogRead(MQ2_PIN);

  // Read Sound Sensor
  int soundLevel = analogRead(SOUND_PIN);

  // Read Emergency Button
  int emergency = (digitalRead(EMERGENCY_BUTTON) == LOW) ? 1 : 0;

  // Send data to ESP32
  espSerial.print("Temp:");
  espSerial.print(temperature);

  espSerial.print(",Humidity:");
  espSerial.print(humidity);

  espSerial.print(",Bed:");
  espSerial.print(bedDistance);

  espSerial.print(",Door:");
  espSerial.print(doorDistance);

  espSerial.print(",Gas:");
  espSerial.print(gasLevel);

  espSerial.print(",Sound:");
  espSerial.print(soundLevel);

  espSerial.print(",Emergency:");
  espSerial.println(emergency);

  // Display data in Arduino Serial Monitor
  Serial.print("Temp: ");
  Serial.print(temperature);
  Serial.print(" C | Humidity: ");
  Serial.print(humidity);
  Serial.print(" % | Bed: ");
  Serial.print(bedDistance);
  Serial.print(" cm | Door: ");
  Serial.print(doorDistance);
  Serial.print(" cm | Gas: ");
  Serial.print(gasLevel);
  Serial.print(" | Sound: ");
  Serial.print(soundLevel);
  Serial.print(" | Emergency: ");
  Serial.println(emergency);

  delay(2000);
}
