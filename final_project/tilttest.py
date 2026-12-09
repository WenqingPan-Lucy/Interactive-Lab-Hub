import time
import pi_servo_hat
# Sunny tilt servo: test separately from the pan servo.
# Channel 1 controls the second servo.
channel = 1
activeangle = 90
restangle = 110
minangle = 70
maxangle = 110
step = 5
angle = None
servo = pi_servo_hat.PiServoHat()
if not servo.is_connected():
    print("Servo board not found")
    raise SystemExit(1)
# Do not call servo.restart(): it would reset the PWM controller for all channels.
print("Sunny tilt servo test")
print("Remove the servo horn or mechanical load before first testing.")
print("Use only channel 1. Stop any other servo-control program.")
print("c = center at 90 degrees")
print("r = test RESTING angle (110 degrees)")
print("w = test WAKING/ACTIVE angle (90 degrees)")
print("+ = increase angle by 5 degrees")
print("- = decrease angle by 5 degrees")
print("q = quit")
try:
    while True:
        command = input("Command: ").strip().lower()
        if command == "q":
            break
        if angle is None and command != "c":
            print("First type c to set the center position.")
            continue
        if command == "c" or command == "w":
            target = activeangle
        elif command == "r":
            target = restangle
        elif command == "+" or command == "-":
            if angle is None:
                print("First type c to set the center position.")
                continue
            if command == "+":
                target = min(maxangle, angle + step)
            else:
                target = max(minangle, angle - step)
        else:
            print("Unknown command. Use c, r, w, +, -, or q.")
            continue
        if angle is None:
            # The first movement may be sudden because the actual shaft angle is unknown.
            print("Moving to center. Keep hands and objects clear.")
            servo.move_servo_position(channel, target, 180)
            angle = target
            time.sleep(0.5)
        else:
            # Move in one-degree increments to reduce sudden movement.
            while angle != target:
                if target > angle:
                    angle += 1
                else:
                    angle -= 1
                servo.move_servo_position(channel, angle, 180)
                time.sleep(0.04)
        print("Tilt command angle:", angle)
except KeyboardInterrupt:
    print("Tilt test interrupted")
finally:
    print("Tilt test finished. Servo may continue holding its final position.")
