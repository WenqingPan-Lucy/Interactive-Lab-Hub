import cv2
import time
import pi_servo_hat
# Sunny: automatic tilt based on the fixed camera's face detection.
# Test channel 1 only. Leave pantracking.py and main.py stopped.
channel = 1
activeangle = 90
restangle = 200
waitseconds = 1
stepseconds = 0.03
camera = cv2.VideoCapture(0, cv2.CAP_V4L2)
camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
face = cv2.CascadeClassifier('/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml')
if not camera.isOpened() or face.empty():
    print('Camera or face detector failed')
    camera.release()
    raise SystemExit(1)
servo = pi_servo_hat.PiServoHat()
if not servo.is_connected():
    print('Servo board not found')
    camera.release()
    raise SystemExit(1)
# Do not restart the controller: that could reset the other servo channel.
angle = activeangle
servo.move_servo_position(channel, angle, 180)
state = 'ACTIVE'
target = activeangle
lastseen = time.monotonic()
lastmove = time.monotonic()
lastprint = 0
seen = 0
print('Sunny Auto Tilt started: channel 1 only')
print('ACTIVE = 90 degrees; RESTING = 110 degrees')
print('Keep the servo unloaded, and press Ctrl+C to stop.')
try:
    while True:
        ok, img = camera.read()
        if not ok:
            print('Cannot read camera')
            break
        now = time.monotonic()
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        faces = face.detectMultiScale(gray, 1.1, 5, minSize=(50, 50))
        visible = len(faces) > 0
        if visible:
            lastseen = now
            seen = min(seen + 1, 3)
            if state == 'RESTING' and seen >= 3:
                state = 'WAKING'
                target = activeangle
                print('Face detected. Sunny -> WAKING')
        else:
            seen = 0
            if now - lastseen >= waitseconds and state != 'RESTING':
                state = 'RESTING'
                target = restangle
                print('No face for 15 seconds. Sunny -> RESTING')
        # Move one degree at a time while continuing to read camera frames.
        if angle != target and now - lastmove >= stepseconds:
            if target > angle:
                angle += 1
            else:
                angle -= 1
            servo.move_servo_position(channel, angle, 180)
            lastmove = now
            if angle == target:
                if state == 'WAKING':
                    state = 'ACTIVE'
                print('Sunny ->', state, '| Tilt angle:', angle)
        if now - lastprint >= 2:
            print('Face:', 'YES' if visible else 'NO', '| State:', state, '| Tilt:', angle)
            lastprint = now
        time.sleep(0.04)
except KeyboardInterrupt:
    print('Auto Tilt stopped')
finally:
    camera.release()
    print('Camera released. Servo stays at its last commanded angle.')
