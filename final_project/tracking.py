
import cv2
import time
import math
# Camera settings
camera = 0
width = 640
height = 480
# Servo settings
useservo = False
channel = 0
centerangle = 90
minangle = 60
maxangle = 120
direction = 1
# Estimated horizontal field of view of the webcam
fov = 70
# Tracking settings
deadzone = 25
smooth = 0.25
maxspeed = 60
resttime = 15
# Open camera
cam = cv2.VideoCapture(camera, cv2.CAP_V4L2)
cam.set(cv2.CAP_PROP_FRAME_WIDTH, width)
cam.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
# Load face detector
face = cv2.CascadeClassifier("/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml")
if not cam.isOpened() or face.empty():
    print("Error: Camera or face detector failed")
    cam.release()
    exit()
# Initialize servo
servo = None
angle = float(centerangle)
target = float(centerangle)
if useservo:
    import pi_servo_hat
    servo = pi_servo_hat.PiServoHat()
    if not servo.is_connected():
        cam.release()
        raise RuntimeError("Servo board not connected")
    servo.restart()
    servo.move_servo_position(channel, int(angle), 180)
# Initialize tracking
lastseen = time.monotonic()
lasttime = time.monotonic()
lastprint = 0
lastservo = round(angle)
state = "ACTIVE"
visible = False
print("Sunny Fixed Camera Tracking Started!")
print("Camera stays fixed. Flower follows face position.")
print("Servo simulation:", not useservo)
print("Press Ctrl+C to stop.")
try:
    while True:
        ok, img = cam.read()
        if not ok:
            print("Error: Cannot read camera")
            break
        now = time.monotonic()
        dt = now - lasttime
        lasttime = now
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        faces = face.detectMultiScale(gray, 1.1, 5, minSize=(50, 50))
        if len(faces) > 0:
            # Select the largest face
            x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
            facex = x + w // 2
            framecenter = img.shape[1] // 2
            error = facex - framecenter
            lastseen = now
            if not visible:
                print("Face detected!")
                visible = True
            if state == "RESTING":
                print("Sunny waking up!")
                state = "ACTIVE"
            # Calculate target angle from fixed camera
            focal = framecenter / math.tan(math.radians(fov / 2))
            offset = math.degrees(math.atan(error / focal))
            if abs(error) <= deadzone:
                offset = 0
            target = centerangle + direction * offset
            # Limit target angle
            target = max(minangle, min(maxangle, target))
            # Smooth the target angle
            angle = angle + (target - angle) * smooth
            # Limit movement speed
            maxmove = maxspeed * dt
            if abs(angle - lastservo) > maxmove:
                if angle > lastservo:
                    angle = lastservo + maxmove
                else:
                    angle = lastservo - maxmove
            # Send new angle to servo
            newangle = round(angle)
            if newangle != lastservo:
                if useservo:
                    servo.move_servo_position(channel, newangle, 180)
                lastservo = newangle
            # Print tracking information
            if now - lastprint >= 0.5:
                if error < -deadzone:
                    position = "LEFT"
                elif error > deadzone:
                    position = "RIGHT"
                else:
                    position = "CENTER"
                print("Face:", facex, "| Position:", position, "| Target:", round(target, 1), "| Servo:", lastservo)
                lastprint = now
        else:
            if visible:
                print("Face lost. Holding current angle.")
                visible = False
            if now - lastseen >= resttime and state != "RESTING":
                state = "RESTING"
                print("Sunny is resting.")
                print("Current angle:", lastservo)
            # No face: keep the last servo angle
        time.sleep(0.1)
except KeyboardInterrupt:
    print("Sunny tracking stopped.")
finally:
    cam.release()
    print("Camera released.")
