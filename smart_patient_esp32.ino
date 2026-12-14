/*
  SMART HEALTHCARE - Patient Monitoring System (ESP32 Bluetooth bridge)
  ---------------------------------------------------------------------
  Receives sensor data from the Arduino Uno and sends it to a phone over Bluetooth.

  Data from the Arduino looks like:
    Temp:28.70,Humidity:64.00,Bed:207.93,Door:294.47,Gas:121,Sound:459,Emergency:0

  When Emergency:1 is received, the ESP32 also sends:  !!! EMERGENCY ALERT !!!

  WIRING (Arduino Uno <-> ESP32)
  ------------------------------
  Arduino D11 (TX)  ->  ESP32 GPIO16 (RX2)   *use a voltage divider: 1k + 2k resistors (5V -> 3.3V)
  Arduino D10 (RX)  <-  ESP32 GPIO17 (TX2)   (optional, not used for sending data)
  Arduino GND       ->  ESP32 GND            (common ground is required)

  PHONE
  -----
  1. Install "Serial Bluetooth Terminal" (Android).
  2. Pair with the Bluetooth device "Smart_Patient_Monitor".
  3. Open the app -> Devices -> select it -> Connect.

  Board: "ESP32 Dev Module" (classic ESP32 - Bluetooth Classic is needed)
  Author: Anantha Lakshmi K
*/

#include "BluetoothSerial.h"

#if !defined(CONFIG_BT_ENABLED) || !defined(CONFIG_BLUEDROID_ENABLED)
#error Bluetooth is not enabled. Select a classic ESP32 board (e.g. ESP32 Dev Module).
#endif

BluetoothSerial SerialBT;

#define RXD2 16          // ESP32 pin that receives data from the Arduino
#define TXD2 17          // ESP32 pin that sends data to the Arduino
#define ARDUINO_BAUD 4800  // must match espSerial.begin(4800) in the Arduino code
#define LED_PIN 2        // on-board LED on most ESP32 boards

String line = "";

void setup() {
  Serial.begin(115200);                                   // USB debug output
  Serial2.begin(ARDUINO_BAUD, SERIAL_8N1, RXD2, TXD2);    // link to Arduino Uno
  SerialBT.begin("Smart_Patient_Monitor");                // Bluetooth device name
  pinMode(LED_PIN, OUTPUT);

  Serial.println("ESP32 ready - pair with 'Smart_Patient_Monitor'");
}

void handleLine(String data) {
  data.trim();
  if (data.length() == 0) return;

  // Forward the reading to the phone and the USB monitor
  SerialBT.println(data);
  Serial.println(data);

  // Emergency alert
  if (data.indexOf("Emergency:1") >= 0) {
    SerialBT.println("!!! EMERGENCY ALERT !!!");
    Serial.println("!!! EMERGENCY ALERT !!!");
    digitalWrite(LED_PIN, HIGH);
  } else {
    digitalWrite(LED_PIN, LOW);
  }
}

void loop() {
  // Read characters from the Arduino until a full line arrives
  while (Serial2.available()) {
    char c = Serial2.read();
    if (c == '\n') {
      handleLine(line);
      line = "";
    } else if (c != '\r') {
      line += c;
      if (line.length() > 200) line = "";   // safety: drop broken lines
    }
  }
}
