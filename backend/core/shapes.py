"""The outline each category gets on the board, like the painted shapes on a tool wall."""

from django.db import models


class Shape(models.TextChoices):
    CAMERA = "camera", "Camera"
    LENS = "lens", "Lens"
    LIGHT = "light", "Light"
    MICROPHONE = "microphone", "Microphone"
    LAPTOP = "laptop", "Laptop"
    DRONE = "drone", "Drone"
    VEHICLE = "vehicle", "Vehicle"
    TOOL = "tool", "Tool"
    SENSOR = "sensor", "Sensor"
    TRIPOD = "tripod", "Tripod"
    CASE = "case", "Case"


# Words in a category's name, without a final "s".
WORDS = {
    Shape.LENS: {"len", "lense", "optic"},
    Shape.CAMERA: {"camera", "camcorder"},
    Shape.LIGHT: {"light", "lighting", "lamp", "led"},
    Shape.MICROPHONE: {"microphone", "mic", "audio", "sound"},
    Shape.LAPTOP: {"laptop", "computer", "notebook", "tablet"},
    Shape.DRONE: {"drone", "uav"},
    Shape.VEHICLE: {"vehicle", "car", "van", "truck"},
    Shape.TOOL: {"tool", "drill", "saw", "wrench"},
    Shape.SENSOR: {"sensor", "gnss", "gps", "scanner", "survey"},
    Shape.TRIPOD: {"tripod", "stand", "gimbal", "support"},
}


def shape_for(name: str) -> Shape:
    """A guess from the name, so nobody has to choose one. They can still change it.

    The last word that fits decides: "camera lenses" are lenses, not cameras.
    """
    for word in reversed(name.lower().split()):
        for shape, words in WORDS.items():
            if word.removesuffix("s") in words:
                return shape
    return Shape.CASE
