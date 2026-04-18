from ultralytics import YOLO
from deepface import DeepFace
import logging
from tf_keras.models import load_model

logger = logging.getLogger(__name__)

def load_models():

    logger.info("Loading ML models...")
    return 0