
import time
import pi_servo_hat
# Connect to SparkFun Servo pHAT
servo = pi_servo_hat.PiServoHat()
# Check the I2C connection
if not servo.is_connected():
    print("Error: Servo board not found")
    exit()
print("Servo board connected!")
# Initialize the controller
servo.restart()
time.sleep(1)
# Use channel 0
channel = 0
# Test small angle movements
angles = [90, 85, 90, 95, 90]
try:
    for angle in angles:
        print("Moving to:", angle)
        servo.move_servo_position(channel, angle, 180)
        time.sleep(1)
    print("Servo test completed!")
except KeyboardInterrupt:
    print("Servo test stopped")
except Exception as e:
    print("Servo error:", e)
