"""Módulo Controller: Lip-sync, mapeo de emociones y control de servos."""
from src.controller.transport import BaseTransport, SerialTransport, MockTransport
from src.controller.lipsync import RMSLipSync, EMOTION_EYEBROWS
from src.controller.skull_controller import SkullRobotController

__all__ = [
    "BaseTransport",
    "SerialTransport",
    "MockTransport",
    "RMSLipSync",
    "EMOTION_EYEBROWS",
    "SkullRobotController",
]
