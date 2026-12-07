
import cv2
import math
import time
import pi_servo_hat
# Camera settings
cam = cv2.VideoCapture(0, cv2.CAP_V4L2)
cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
face = cv2.CascadeClassifier("/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml")
# Servo settings
channel = 0
centerangle = 90
minangle = 40
maxangle = 180
direction = 1
gain = 3.0
# Tracking settings
fov = 70
deadzone = 25
smooth = 0.25
speed = 60
# Check camera
if not cam.isOpened() or face.empty():
    print("Camera or face detector failed")
    cam.release()
    exit()
# Connect servo
servo = pi_servo_hat.PiServoHat()
if not servo.is_connected():
    print("Servo board not found")
    cam.release()
    exit()
servo.restart()
angle = 90.0
target = 90.0
lastsent = 90
servo.move_servo_position(channel, 90, 180)
time.sleep(1)
# Initialize tracking
filtered = None
lastseen = time.monotonic()
lasttime = time.monotonic()
lastsend = time.monotonic()
lastprint = 0
resting = False
print("Sunny Pan Tracking Started!")
print("Move your head left and right.")
print("Press Ctrl+C to stop.")
try:
    while True:
        ok, img = cam.read()
        if not ok:
            print("Cannot read camera")
            break
        now = time.monotonic()
        dt = min(now - lasttime, 0.3)
        lasttime = now
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        faces = face.detectMultiScale(gray, 1.1, 5, minSize=(50, 50))
        if len(faces) > 0:
            x, y, w, h = faces[0]
            facex = x + w // 2
            lastseen = now
            if resting:
                print("Sunny is waking up!")
                resting = False
            # Smooth face position
            if filtered is None:
                filtered = float(facex)
            else:
                filtered = filtered * 0.65 + facex * 0.35
            # Calculate face position relative to camera center
            center = img.shape[1] / 2
            error = filtered - center
            # Ignore small movements near the center
            if abs(error) <= deadzone:
                adjusted = 0
                position = "CENTER"
            elif error < 0:
                adjusted = error + deadzone
                position = "LEFT"
            else:
                adjusted = error - deadzone
                position = "RIGHT"
            # Convert camera position into servo target angle
            focal = center / math.tan(math.radians(fov / 2))
            offset = math.degrees(math.atan(adjusted / focal))
            target = centerangle + direction * offset * gain
            target = max(minangle, min(maxangle, target))
            # Smooth servo movement
            desired = angle + (target - angle) * smooth
            maxmove = speed * dt
            move = desired - angle
            move = max(-maxmove, min(maxmove, move))
            angle = angle + move
            # Send movement commands to the real servo
            newangle = round(angle)
            if now - lastsend >= 0.12 and newangle != lastsent:
                servo.move_servo_position(channel, newangle, 180)
                lastsent = newangle
                lastsend = now
            # Print tracking information
            if now - lastprint >= 0.7:
                print("Face:", facex, "| Position:", position, "| Target:", round(target, 1), "| Servo:", lastsent)
                lastprint = now
        else:
            # Hold current angle when no face is visible
            if now - lastseen > 2:
                filtered = None
            if now - lastseen >= 15 and not resting:
                print("No face for 15 seconds. Sunny is resting.")
                resting = True
        time.sleep(0.06)
except KeyboardInterrupt:
    print("Tracking stopped")
finally:
    cam.release()
    print("Camera released")
    print("Servo stays at its last commanded position")
