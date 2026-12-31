"""Puts all pictures of a test next to each other, small enough to print in a log."""

import sys
from io import BytesIO
from pathlib import Path

from PIL import Image

pictures = [Image.open(path) for path in sorted(Path(__file__).parent.glob("results/*.png"))]
width = 400
pictures = [p.convert("RGB").resize((width, p.height * width // p.width)) for p in pictures]
sheet = Image.new("RGB", ((width + 10) * len(pictures), max(p.height for p in pictures)), "#888")
for index, picture in enumerate(pictures):
    sheet.paste(picture, (index * (width + 10), 0))
result = BytesIO()
sheet.save(result, "JPEG", quality=70)
sys.stdout.buffer.write(result.getvalue())
