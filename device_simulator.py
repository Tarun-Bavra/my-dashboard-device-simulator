import random
import time
import json
import logging
import paho.mqtt.client as mqtt
import requests

# =======================
# Logging setup
# =======================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S"
)

# =======================
# Global credentials & device ID
# =======================
USERNAME = "tarunbavra@gmail.com"  # backend login
PASSWORD = "12345678"
DEVICE_ID = 1  # must exist in your backend devices table

# Alarm thresholds
TEMP_HIGH_THRESHOLD = 28.0
TEMP_LOW_THRESHOLD = 22.0
HUMIDITY_HIGH_THRESHOLD = 80.0
HUMIDITY_LOW_THRESHOLD = 30.0

# =======================
# MQTT configuration
# =======================
BROKER = "localhost"
PORT = 1883
TOPIC = "device/temperature_humidity"

# =======================
# Backend URLs
# =======================
API_URL = "http://localhost:8080/api/telemetry/add"
ALARM_API_URL = "http://localhost:8080/api/alarms/create"
DEVICE_API_URL = "http://localhost:8080/api/devices"

# =======================
# Authenticated session
# =======================
session = requests.Session()
JWT_TOKEN = None

# =======================
# MQTT callback
# =======================
def on_connect(client, userdata, flags, rc):
    if rc == 0:
        logging.info("Connected to MQTT Broker successfully!")
    else:
        logging.error(f"Failed to connect to MQTT Broker, return code {rc}")

client = mqtt.Client()
client.on_connect = on_connect
client.connect(BROKER, PORT)
client.loop_start()

# =======================
# Backend login
# =======================
def login_backend(username, password):
    """Authenticate and get JWT token"""
    global JWT_TOKEN
    login_url = "http://localhost:8080/api/auth/login"
    payload = {"email": username, "password": password}

    try:
        response = session.post(login_url, json=payload)
        if response.status_code == 200:
            JWT_TOKEN = response.json().get("token")
            if JWT_TOKEN:
                session.headers.update({"Authorization": f"Bearer {JWT_TOKEN}"})
                logging.info("Logged in successfully. JWT obtained.")
            else:
                logging.error("JWT token missing in login response.")
        else:
            logging.error(f"Login failed: {response.status_code} {response.text}")
    except Exception:
        logging.exception("Error during backend login")

# =======================
# Ensure device exists
# =======================
def ensure_device_exists(device_id):
    """Check if device exists; if not, create it"""
    try:
        resp = session.get(f"{DEVICE_API_URL}/{device_id}")
        if resp.status_code == 200:
            logging.info(f"Device {device_id} already exists.")
            return True
        elif resp.status_code == 404:
            logging.info(f"Device {device_id} not found. Creating...")
            payload = {"id": device_id, "name": f"Simulated-Device-{device_id}"}
            create_resp = session.post(f"{DEVICE_API_URL}/create", json=payload)
            if create_resp.status_code == 200:
                logging.info(f"Device {device_id} created successfully.")
                return True
            else:
                logging.error(f"Failed to create device: {create_resp.status_code} {create_resp.text}")
                return False
        else:
            logging.error(f"Unexpected response: {resp.status_code} {resp.text}")
            return False
    except Exception:
        logging.exception("Error ensuring device exists")
        return False

# =======================
# Telemetry
# =======================
def generate_telemetry():
    """Random temperature and humidity"""
    temperature = round(random.uniform(20.0, 30.0), 2)
    humidity = round(random.uniform(25.0, 85.0), 2)
    return temperature, humidity

def send_to_backend(temp, hum):
    """Send telemetry to backend"""
    global JWT_TOKEN
    if not JWT_TOKEN:
        login_backend(USERNAME, PASSWORD)
        if not JWT_TOKEN:
            logging.error("Cannot send telemetry without JWT. Skipping.")
            return

    payload = {
        "deviceId": DEVICE_ID,
        "temperature": temp,
        "humidity": hum
    }

    try:
        response = session.post(API_URL, json=payload)
        if response.status_code == 200:
            logging.info(f"Sent telemetry: Temp={temp}°C, Hum={hum}%")
        else:
            logging.error(f"Failed to send telemetry: {response.status_code} {response.text}")
    except Exception:
        logging.exception("Error sending telemetry")

# =======================
# Alarms
# =======================
def send_alarm_to_backend(device_id, severity, message):
    """Send alarm to backend"""
    global JWT_TOKEN
    if not JWT_TOKEN:
        login_backend(USERNAME, PASSWORD)
        if not JWT_TOKEN:
            logging.error("Cannot send alarm without JWT. Skipping.")
            return

    alarm_type = "TEMPERATURE" if "temperature" in message.lower() else "HUMIDITY"
    payload = {
        "deviceId": device_id,   # ✅ FIXED: match AlarmRequest DTO
        "type": alarm_type,
        "severity": severity,
        "status": "ACTIVE",
        "message": message
    }

    try:
        response = session.post(ALARM_API_URL, json=payload)
        if response.status_code == 200:
            logging.info(f"Alarm sent: {payload}")
        elif response.status_code == 401:
            logging.warning("JWT expired. Re-authenticating...")
            login_backend(USERNAME, PASSWORD)
            response = session.post(ALARM_API_URL, json=payload)
            if response.status_code == 200:
                logging.info(f"Alarm sent after refresh: {payload}")
            else:
                logging.error(f"Failed after refresh: {response.status_code} {response.text}")
        else:
            logging.error(f"Failed to send alarm: {response.status_code} {response.text}")
    except Exception:
        logging.exception("Error sending alarm")

# =======================
# MQTT publish
# =======================
def publish_to_mqtt(temp, hum):
    """Publish telemetry to MQTT broker"""
    payload = json.dumps({"temperature": temp, "humidity": hum})
    client.publish(TOPIC, payload)
    logging.info(f"Published MQTT: {payload}")

# =======================
# Main loop
# =======================
if __name__ == "__main__":
    logging.info("Starting telemetry simulation...")
    login_backend(USERNAME, PASSWORD)

    if not ensure_device_exists(DEVICE_ID):
        logging.error(f"Failed to ensure device {DEVICE_ID} exists. Exiting.")
        exit(1)

    try:
        while True:
            temp, hum = generate_telemetry()

            # Publish telemetry
            publish_to_mqtt(temp, hum)

            # Send telemetry to backend
            send_to_backend(temp, hum)

            # Alarm conditions
            if temp > TEMP_HIGH_THRESHOLD:
                send_alarm_to_backend(DEVICE_ID, "CRITICAL", f"High temperature detected: {temp}°C")
            elif temp < TEMP_LOW_THRESHOLD:
                send_alarm_to_backend(DEVICE_ID, "WARNING", f"Low temperature detected: {temp}°C")

            if hum > HUMIDITY_HIGH_THRESHOLD:
                send_alarm_to_backend(DEVICE_ID, "WARNING", f"High humidity detected: {hum}%")
            elif hum < HUMIDITY_LOW_THRESHOLD:
                send_alarm_to_backend(DEVICE_ID, "CRITICAL", f"Low humidity detected: {hum}%")

            time.sleep(5)

    except KeyboardInterrupt:
        logging.info("Simulation stopped by user.")
        client.loop_stop()
        client.disconnect()
