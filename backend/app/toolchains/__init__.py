from .arduino import ArduinoToolchain
from .esp32 import Esp32Toolchain
from .gcc import GccToolchain
from .qnx import QnxToolchain

REGISTRY = {"qnx": QnxToolchain(), "gcc": GccToolchain(), "esp32": Esp32Toolchain(), "arduino": ArduinoToolchain()}


def get(tid: str):
    return REGISTRY[tid]
