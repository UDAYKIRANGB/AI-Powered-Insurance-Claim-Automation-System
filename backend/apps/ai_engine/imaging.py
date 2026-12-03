"""Perceptual hashing (dHash) to catch the same / lightly edited photo reused across claims."""
from PIL import Image, ImageOps


def dhash(source, size=8):
    with Image.open(source) as img:
        img = ImageOps.exif_transpose(img).convert('L').resize((size + 1, size), Image.Resampling.LANCZOS)
        px = img.tobytes()
    bits = 0
    for row in range(size):
        for col in range(size):
            bits = (bits << 1) | (px[row * (size + 1) + col] > px[row * (size + 1) + col + 1])
    return f'{bits:016x}'


def hamming(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count('1')
