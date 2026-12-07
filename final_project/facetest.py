
import cv2
cam = cv2.VideoCapture(0, cv2.CAP_V4L2)
face = cv2.CascadeClassifier("/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml")
if face.empty():
    print("Error: Face detection model not found")
elif not cam.isOpened():
    print("Error: Cannot open camera")
else:
    ok = False
    for i in range(15):
        ok, img = cam.read()
        if not ok:
            break
    if ok:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        faces = face.detectMultiScale(gray, 1.1, 5, minSize=(50, 50))
        if len(faces) > 0:
            x, y, w, h = faces[0]
            center = x + w // 2
            width = img.shape[1]
            if center < width // 3:
                position = "LEFT"
            elif center > width * 2 // 3:
                position = "RIGHT"
            else:
                position = "CENTER"
            print("Face detected!")
            print("Face center:", center)
            print("Position:", position)
            cv2.rectangle(img, (x, y), (x + w, y + h), (0, 255, 0), 2)
            cv2.putText(img, position, (30, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        else:
            print("No face detected")
        cv2.imwrite("face.jpg", img)
        print("Saved face.jpg")
    else:
        print("Error: Cannot read camera")
cam.release()
