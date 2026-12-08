"""Conservative charting of explicitly selected numeric table columns."""
import math
from pathlib import Path


def numeric_series(rows, column):
    if len(rows) < 2 or not 1 <= column < len(rows[0]):
        raise ValueError("choose a numeric column after the label column")
    labels, values = [], []
    for row in rows[1:]:
        if len(row) != len(rows[0]) or not str(row[0]).strip():
            raise ValueError("table must be rectangular with labels")
        value = float(row[column])
        if not math.isfinite(value):
            raise ValueError("non-finite data")
        labels.append(str(row[0]))
        values.append(value)
    if len(labels) > 20:
        raise ValueError("chart supports up to 20 rows")
    return labels, values


def draw_chart(rows, column, output):
    from PIL import Image, ImageDraw, ImageFont

    labels, values = numeric_series(rows, column)
    image = Image.new("RGB", (1200, 900), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=23)
    draw.text((30, 20), str(rows[0][column])[:70], fill="black", font=font)
    lo, hi = min(0, min(values)), max(0, max(values))
    span = hi - lo or 1
    def x(v):
        return 300 + int(700 * (v - lo) / span)

    zero = x(0)
    draw.line((zero, 80, zero, 850), fill="black", width=2)
    height = 750 // len(labels)
    for i, (label, value) in enumerate(zip(labels, values)):
        y = 90 + i * height
        draw.text((20, y), label[:20], fill="black", font=font)
        draw.rectangle((min(zero, x(value)), y, max(zero, x(value)), y + min(25, height - 4)),
                       fill="#2878b5")
        draw.text((1020, y), f"{value:.5g}", fill="black", font=font)
    image.save(Path(output))
