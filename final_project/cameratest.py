
import cv2
cam = cv2.VideoCapture(0, cv2.CAP_V4L2)
cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
if not cam.isOpened():
    print("Error: Cannot open camera")
else:
    ok = False
    for i in range(15):
        ok, frame = cam.read()
        if not ok:
            break
    if ok:
        cv2.imwrite("sunnytest.jpg", frame)
        print("Success! Photo saved as sunnytest.jpg")
        print("Image size:", frame.shape)
    else:
        print("Error: Cannot capture image")
cam.release()
