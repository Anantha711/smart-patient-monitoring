# 🩺 Smart Patient Monitoring System

**A low-cost IoT system that keeps watch over a patient's room in real time.**

It detects when a patient leaves the bed, tracks movement at the door, monitors room temperature and humidity, catches harmful gases and loud sounds, and raises an instant alert when the emergency button is pressed. Readings go to a live dashboard over USB and to a phone over **Bluetooth**.

> 💡 Designed, wired, programmed, and tested entirely by me: hardware, firmware, and dashboard.

![Hardware setup](1-hardware-setup.jpg)

---

## 🎥 Demo

**One press of the emergency button, and the dashboard alerts instantly.**

https://github.com/user-attachments/assets/a582cd60-90a6-4c78-ac32-2e98b2589535


---

## 🚨 The Problem


A patient falls out of bed at 3 AM, and nobody notices.
In hospitals, care homes, and homes with elderly people, caregivers can't watch every patient every minute. This system watches for them, around the clock.

---

## ✨ Features

| Sensor | What it does |
|---|---|
| 🛏️ **Bed ultrasonic sensor** | Detects when the patient leaves the bed |
| 🚪 **Door ultrasonic sensor** | Tracks movement in and out of the room |
| 🌡️ **DHT11** | Monitors room temperature and humidity |
| 💨 **MQ-2 gas sensor** | Detects smoke or harmful gases early |
| 🔊 **Sound sensor** | Picks up loud noises or signs of distress |
| 🚨 **Emergency button** | One press raises an instant **EMERGENCY ALERT** |

---

## ⚙️ How It Works

```
                         ┌──(USB)────────► Python dashboard (laptop)
 Sensors ──► Arduino Uno ┤
                         └──► ESP32 ──(Bluetooth)──► Phone
```

1. The **Arduino Uno** reads all the sensors every 2 seconds.
2. It sends the readings to the laptop over **USB** and to the **ESP32**.
3. The **ESP32** forwards them to a phone over **Bluetooth**.
4. The **Smart Healthcare dashboard** shows every reading live, with alerts, a room view, and an event log.

**Sample data:**
```
Temp:28.70,Humidity:64.00,Bed:207.93,Door:294.47,Gas:121,Sound:459,Emergency:1
!!! EMERGENCY ALERT !!!
```

---

## 🔌 Pin Connections (Arduino Uno)

| Component | Pin |
|---|---|
| DHT11 data | D2 |
| Bed ultrasonic – TRIG / ECHO | D3 / D4 |
| Door ultrasonic – TRIG / ECHO | D5 / D6 |
| Emergency button (other leg to GND) | D7 |
| MQ-2 gas sensor (AO) | A0 |
| Sound sensor (AO) | A1 |
| ESP32 link – RX / TX | D10 / D11 |

**Arduino ↔ ESP32:** Arduino D11 → ESP32 GPIO16 (through a 1k/2k voltage divider), Arduino D10 ← ESP32 GPIO17, and a common GND.

---

## 📊 Live Dashboard

A custom **Smart Healthcare** dashboard with live gauges, trend graphs, a room view, an event log, and a flashing red alarm with sound when the emergency button is pressed.

![Dashboard](2-live-dashboard.png)

---

## 📡 Emergency Alert over Bluetooth

![Emergency alert](3-bluetooth-emergency-alert.png)

---

## 🧰 Hardware Used

- Arduino Uno
- ESP32
- 2 × HC-SR04 ultrasonic sensors (bed and door)
- DHT11 temperature and humidity sensor
- MQ-2 gas sensor
- Sound sensor module
- Push button (emergency)
- Breadboard and jumper wires

## 💻 Software Used

- Arduino IDE (C/C++)
- Python 3 + pyserial (dashboard backend)
- HTML, CSS, JavaScript (dashboard interface)
- Bluetooth serial communication

---

## 📁 Files

| File | Description |
|---|---|
| `smart_patient_monitoring.ino` | Arduino Uno code (reads all sensors) |
| `smart_patient_esp32.ino` | ESP32 code (sends data to a phone over Bluetooth) |
| `smart_patient_dashboard.py` | Python dashboard (reads the Arduino over USB) |
| `smart-patient-dashboard.html` | Browser-only dashboard (Chrome/Edge, Web Serial) |
| `demo-video.mp4` | Demo of the emergency alert |

---

## 🚀 How to Run

1. Install the **DHT sensor library** (Adafruit) in Arduino IDE.
2. Upload `smart_patient_monitoring.ino` to the **Arduino Uno**.
3. Upload `smart_patient_esp32.ino` to the **ESP32** (board: *ESP32 Dev Module*).
4. *(Phone)* Pair with **Smart_Patient_Monitor** and open a Bluetooth serial terminal app to see live data and alerts.
5. Close the Arduino IDE Serial Monitor.
6. Install the Python library and start the dashboard:
   ```
   pip install pyserial
   python smart_patient_dashboard.py
   ```
7. The dashboard opens in your browser at `http://127.0.0.1:8000`.

Options: `--port COM4` to choose a port, `--list` to see ports, `--demo` to try it without hardware.

---

## 🔮 Future Improvements

- ☁️ Move from Bluetooth to **Wi-Fi/cloud** so alerts reach caregivers anywhere
- 📱 Mobile app with **push notifications**
- ❤️ Add **heart-rate and SpO₂** sensors to track patient vitals
- 🔧 Build a compact **custom PCB** for real-world use

---

## 👤 Author

**Anantha Lakshmi K**
GitHub: [@Anantha711](https://github.com/Anantha711)

⭐ If you found this project interesting, consider giving it a star!
