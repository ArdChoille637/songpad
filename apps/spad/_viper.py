# Lets the machine-code loops (hear.py, tempo.py, loud.py) run as ordinary Python where
# there is no viper (a computer's Python, for the tests). Never imported on the PicoCalc.
def viper(f):
    return f


def ptr8(b):
    return b


def ptr32(b):
    return memoryview(b).cast("i") if isinstance(b, bytearray) else b


def ptr16(b):
    return memoryview(b).cast("H") if isinstance(b, bytearray) else b
