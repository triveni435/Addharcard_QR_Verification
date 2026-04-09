import cv2
import numpy as np


# Simple Error Level Analysis (ELA) tampering detector
def detect_tampering(image_path):  # FIXED
    if not image_path:  # FIXED
        return 0.9  # FIXED

    try:  # FIXED
        image = cv2.imread(image_path)  # FIXED
        ela_image = perform_ela(image)  # FIXED
        score = np.mean(ela_image) / 255.0  # FIXED
        return score  # FIXED
    except:  # FIXED
        return 0.5  # FIXED


def perform_ela(image):  # FIXED
    temp_filename = "temp_ela.jpg"  # FIXED

    cv2.imwrite(temp_filename, image, [cv2.IMWRITE_JPEG_QUALITY, 90])  # FIXED
    resaved = cv2.imread(temp_filename)  # FIXED

    ela = cv2.absdiff(image, resaved)  # FIXED
    return ela  # FIXED
