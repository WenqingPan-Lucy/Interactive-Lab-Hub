
import pi_servo_hat
import time
servo = pi_servo_hat.PiServoHat()
if not servo.is_connected():
    print("Servo board not found")
    exit()
servo.restart()
servo.move_servo_position(0, 90, 180)
print("Servo moved to 90 degrees")
time.sleep(2)
print("Center calibration command completed")
