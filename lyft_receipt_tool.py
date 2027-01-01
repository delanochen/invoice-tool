"""Lyft 收据图片生成工具 - 路由注册与 PNG 渲染。

按用户输入的手机状态栏时间、乘车日期/时间、里程与时长，随机生成电池电量、
等待时长（3-7 分钟 + 随机秒数）、Promo、Lyft Cash、Visa 尾号与司机头像，
并渲染成与真实 Lyft 支付截图一致的手机截图 PNG。
"""
from __future__ import annotations

import io
import random
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from flask import abort, render_template, request, send_file
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
FONT_DIR = ROOT / "static" / "fonts"
AVATAR_DIR = ROOT / "static" / "lyft_avatars"

WIDTH, HEIGHT = 1080, 2340

INK = (28, 28, 30)
MUTED = (108, 108, 112)
LINE = (228, 228, 231)
BAND = (244, 244, 246)
LYFT_GREEN = (0, 177, 79)
VISA_BLUE = (26, 31, 113)
STATUS_RED = (168, 42, 34)
BATTERY_GRAY = (150, 155, 160)

DRIVER_NAMES = [
    "Michael", "David", "James", "Robert", "John", "Daniel", "Christopher",
    "Andrew", "Matthew", "Joshua", "Ryan", "Brian", "Kevin", "Eric",
    "Steven", "Thomas", "Mark", "Paul", "Jason", "Jeffrey",
    "Jessica", "Emily", "Sarah", "Laura", "Amanda", "Jennifer", "Ashley",
]
CAR_MODELS = [
    "Hyundai Sonata", "Toyota Camry", "Honda Accord", "Ford Fusion",
    "Nissan Altima", "Chevrolet Malibu", "Kia Optima", "Mazda6",
    "Toyota Corolla", "Honda Civic", "Volkswagen Jetta", "Subaru Legacy",
    "Tesla Model 3", "Hyundai Elantra",
]


@lru_cache(maxsize=64)
def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    filename = "VeraBd.ttf" if bold else "Vera.ttf"
    path = FONT_DIR / filename
    if path.exists():
        return ImageFont.truetype(str(path), size)
    # Fallback for environments where bundled fonts are unavailable.
    return ImageFont.load_default(size=size)


def _avatar_paths() -> list[Path]:
    if not AVATAR_DIR.is_dir():
        return []
    return sorted(AVATAR_DIR.glob("*.jpg")) + sorted(AVATAR_DIR.glob("*.png"))


def parse_ride_date(value: str) -> str:
    """Convert YYYY-MM-DD (from the date picker) to MM/DD/YY as shown by Lyft."""
    raw = (value or "").strip()
    if not raw:
        return datetime.now().strftime("%m/%d/%y")
    try:
        return datetime.strptime(raw, "%Y-%m-%d").strftime("%m/%d/%y")
    except ValueError:
        return raw


def normalize_ride_time(value: str) -> str:
    """Accept either '7:53 PM' or '19:53' and render '7:53 PM'."""
    raw = (value or "").strip()
    if not raw:
        return "7:53 PM"
    for fmt in ("%I:%M%p", "%H:%M"):
        try:
            parsed = datetime.strptime(raw.upper().replace(" ", ""), fmt)
            hour12 = parsed.hour % 12 or 12
            return f"{hour12}:{parsed.minute:02d} {'AM' if parsed.hour < 12 else 'PM'}"
        except ValueError:
            continue
    return raw


def wait_time_fee(wait_minutes: int, wait_seconds: int) -> float:
    """Lyft 等待费约 $0.425/分钟；示例 2 min 24 sec = $1.02。"""
    return round((wait_minutes + wait_seconds / 60.0) * 0.425, 2)


def estimate_standard_fare(
    miles: float, minutes: int, wait_minutes: int, wait_seconds: int,
    rng: random.Random | None = None,
) -> float:
    """估算 Lyft Standard 车费。

    锚点：26.6 mi、48 min ≈ $40。起步价 + 里程 + 时长 + 等待时长微调 + 少量随机波动。
    """
    rng = rng or random
    wait_total = wait_minutes + wait_seconds / 60.0
    base = 4.20
    fare = (
        base
        + miles * 1.00
        + minutes * 0.20
        + wait_total * 0.08
        + rng.uniform(-0.25, 0.25)
    )
    return round(max(2.50, fare), 2)


def _positive_float(value, default: float, minimum: float, maximum: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def _positive_int(value, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def build_receipt_data(form, rng: random.Random | None = None) -> dict:
    """Build all displayed values from user input and random draws."""
    rng = rng or random

    status_time = (form.get("status_time") or "9:32").strip()[:16] or "9:32"
    ride_date = parse_ride_date(form.get("ride_date", ""))
    ride_time = normalize_ride_time(form.get("ride_time", ""))
    miles = round(_positive_float(form.get("miles"), 26.6, 0.1, 500.0), 1)
    minutes = _positive_int(form.get("minutes"), 48, 1, 1440)

    battery = rng.randint(5, 99)
    wait_minutes = rng.randint(3, 7)
    wait_seconds = rng.randint(0, 59)
    promo = -round(rng.uniform(0.0, 3.0), 2)
    lyft_cash = round(rng.uniform(0.0, 0.45), 2)
    visa_last4 = f"{rng.randint(0, 9999):04d}"

    standard_fare = estimate_standard_fare(miles, minutes, wait_minutes, wait_seconds, rng)
    fee = wait_time_fee(wait_minutes, wait_seconds)
    visa_amount = round(standard_fare + fee + promo, 2)
    total_charge = round(visa_amount + lyft_cash, 2)

    paths = _avatar_paths()
    avatar = rng.choice(paths) if paths else None

    return {
        "status_time": status_time,
        "battery": battery,
        "ride_date": ride_date,
        "ride_time": ride_time,
        "miles": miles,
        "minutes": minutes,
        "wait_minutes": wait_minutes,
        "wait_seconds": wait_seconds,
        "standard_fare": standard_fare,
        "wait_fee": fee,
        "promo": promo,
        "lyft_cash": lyft_cash,
        "visa_last4": visa_last4,
        "visa_amount": visa_amount,
        "total_charge": total_charge,
        "driver_name": rng.choice(DRIVER_NAMES),
        "car_model": rng.choice(CAR_MODELS),
        "avatar": str(avatar) if avatar else None,
    }


def _draw_text(
    draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str,
    size: int, bold: bool = False, fill=INK,
) -> None:
    draw.text(xy, text, font=_font(size, bold), fill=fill)


def _draw_right_text(
    draw: ImageDraw.ImageDraw, right: int, y: int, text: str,
    size: int, bold: bool = False, fill=INK,
) -> None:
    font = _font(size, bold)
    box = draw.textbbox((0, 0), text, font=font)
    draw.text((right - (box[2] - box[0]), y), text, font=font, fill=fill)


def _draw_chevron(draw: ImageDraw.ImageDraw, x: int, y: int, size: int = 32, width: int = 5) -> None:
    draw.line([(x, y), (x + size * 0.55, y + size * 0.5), (x, y + size)], fill=INK, width=width, joint="curve")


def _draw_person_icon(draw: ImageDraw.ImageDraw, x: int, y: int, color=INK) -> None:
    draw.ellipse((x + 17, y, x + 51, y + 34), outline=color, width=4)
    draw.arc((x, y + 40, x + 68, y + 100), start=188, end=352, fill=color, width=4)


def _draw_status_bar(draw: ImageDraw.ImageDraw, data: dict) -> None:
    _draw_text(draw, (48, 24), data["status_time"], 38, bold=True)

    # "Got Me On The" 红色悬浮通知条（与示例截图一致）
    draw.rounded_rectangle((130, 18, 435, 74), radius=28, fill=STATUS_RED)
    draw.ellipse((146, 30, 178, 62), fill=(255, 255, 255))
    draw.ellipse((155, 39, 169, 53), fill=STATUS_RED)
    _draw_text(draw, (188, 30), "Got Me On The", 30, bold=True, fill=(255, 255, 255))
    draw.ellipse((465, 40, 477, 52), fill=INK)

    # 静音 + 5G + 信号 + 电量
    draw.line([(780, 34), (812, 58)], fill=INK, width=4)
    draw.polygon([(788, 32), (800, 32), (812, 42), (812, 56), (800, 64), (788, 64)], outline=INK)
    _draw_text(draw, (828, 28), "5G", 28, bold=True)
    for idx, bar_height in enumerate((12, 18, 24, 30)):
        bx = 882 + idx * 11
        draw.rounded_rectangle((bx, 62 - bar_height, bx + 7, 62), radius=2, fill=INK)

    battery = data["battery"]
    draw.rounded_rectangle((946, 24, 1026, 66), radius=10, fill=BATTERY_GRAY)
    draw.rounded_rectangle((1027, 36, 1033, 54), radius=3, fill=BATTERY_GRAY)
    # 电量刻度条（浅色底 + 白色高亮）
    fill_width = max(8, int(72 * battery / 100))
    draw.rounded_rectangle((950, 28, 950 + fill_width, 62), radius=7, fill=(120, 126, 132))
    mark = f"{battery}"
    font = _font(28, True)
    box = draw.textbbox((0, 0), mark, font=font)
    draw.text(
        (986 - (box[2] - box[0]) / 2, 30 - box[1]),
        mark, font=font, fill=(255, 255, 255),
    )


def _draw_lyft_logo(draw: ImageDraw.ImageDraw, x: int, y: int) -> None:
    draw.rounded_rectangle((x, y, x + 58, y + 58), radius=8, fill=LYFT_GREEN)
    _draw_text(draw, (x + 6, y + 14), "lyft", 27, bold=True, fill=(255, 255, 255))


def _draw_car(canvas: Image.Image, left: int, top: int, width: int, height: int) -> None:
    """Draw an antialiased dark sedan (3/4 front-left view) on a transparent layer."""
    scale = 4
    w, h = width * scale, height * scale
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def pt(rx: float, ry: float) -> tuple[int, int]:
        return (int(rx * w), int(ry * h))

    # 地面阴影
    d.ellipse((pt(0.04, 0.74), pt(0.97, 0.94)), fill=(0, 0, 0, 42))

    # 车身主体（深灰渐变效果：先底轮廓，再上部高光）
    body = [
        pt(0.03, 0.64), pt(0.06, 0.54), pt(0.24, 0.47), pt(0.39, 0.28),
        pt(0.49, 0.21), pt(0.68, 0.21), pt(0.79, 0.29), pt(0.91, 0.44),
        pt(0.97, 0.49), pt(0.98, 0.66), pt(0.94, 0.72), pt(0.08, 0.72),
        pt(0.03, 0.69),
    ]
    d.polygon(body, fill=(30, 33, 37, 255))
    # 引擎盖与车顶反光
    d.polygon([pt(0.07, 0.54), pt(0.24, 0.47), pt(0.39, 0.28), pt(0.49, 0.22),
               pt(0.48, 0.32), pt(0.26, 0.49), pt(0.09, 0.58)], fill=(72, 77, 84, 255))
    d.polygon([pt(0.49, 0.22), pt(0.68, 0.22), pt(0.79, 0.30), pt(0.68, 0.29),
               pt(0.50, 0.27)], fill=(88, 93, 100, 255))
    # 侧窗
    d.polygon([pt(0.41, 0.34), pt(0.50, 0.25), pt(0.60, 0.25), pt(0.59, 0.43),
               pt(0.37, 0.43)], fill=(38, 48, 58, 255))
    d.polygon([pt(0.62, 0.25), pt(0.69, 0.26), pt(0.78, 0.36), pt(0.83, 0.43),
               pt(0.61, 0.43)], fill=(34, 44, 54, 255))
    # 车窗高光
    d.line([pt(0.45, 0.33), pt(0.51, 0.27), pt(0.58, 0.27)], fill=(140, 155, 168, 160), width=scale)
    # 门缝与把手
    d.line([pt(0.60, 0.43), pt(0.60, 0.70)], fill=(14, 16, 18, 255), width=scale)
    d.line([pt(0.37, 0.42), pt(0.35, 0.70)], fill=(14, 16, 18, 255), width=scale)
    d.rounded_rectangle((pt(0.50, 0.50), pt(0.56, 0.53)), radius=scale, fill=(120, 126, 132, 255))
    d.rounded_rectangle((pt(0.66, 0.50), pt(0.72, 0.53)), radius=scale, fill=(120, 126, 132, 255))
    # 后视镜
    d.polygon([pt(0.36, 0.41), pt(0.32, 0.40), pt(0.31, 0.46), pt(0.36, 0.46)], fill=(32, 35, 39, 255))
    # 前大灯 / 进气格栅 / 尾灯
    d.polygon([pt(0.05, 0.56), pt(0.17, 0.52), pt(0.19, 0.58), pt(0.06, 0.61)],
              fill=(226, 235, 242, 255))
    d.polygon([pt(0.04, 0.62), pt(0.16, 0.61), pt(0.15, 0.67), pt(0.04, 0.67)],
              fill=(16, 18, 20, 255))
    d.polygon([pt(0.93, 0.50), pt(0.97, 0.51), pt(0.97, 0.56), pt(0.92, 0.55)],
              fill=(186, 38, 42, 255))
    # 车轮
    for cx in (0.23, 0.78):
        d.ellipse((pt(cx - 0.085, 0.59), pt(cx + 0.085, 0.85)), fill=(12, 13, 15, 255))
        d.ellipse((pt(cx - 0.052, 0.63), pt(cx + 0.052, 0.81)), fill=(140, 145, 150, 255))
        d.ellipse((pt(cx - 0.036, 0.65), pt(cx + 0.036, 0.79)), fill=(60, 64, 69, 255))
        d.ellipse((pt(cx - 0.012, 0.69), pt(cx + 0.012, 0.75)), fill=(170, 175, 180, 255))

    layer = layer.resize((width, height), Image.Resampling.LANCZOS)
    canvas.paste(layer, (left, top), layer)


def _draw_avatar(canvas: Image.Image, cx: int, cy: int, radius: int, path: str | None) -> None:
    if path and Path(path).is_file():
        with Image.open(path) as src:
            portrait = src.convert("RGB")
            side = min(portrait.size)
            left = (portrait.width - side) // 2
            # 头像偏上构图，确保大头像完整落在圆形中
            top = max(0, (portrait.height - side) // 2 - int(side * 0.08))
            portrait = portrait.crop((left, top, left + side, top + side))
            portrait = portrait.resize((radius * 2, radius * 2), Image.Resampling.LANCZOS)
            mask = Image.new("L", (radius * 2, radius * 2), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, radius * 2 - 1, radius * 2 - 1), fill=255)
            canvas.paste(portrait, (cx - radius, cy - radius), mask)
    else:
        draw = ImageDraw.Draw(canvas)
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(215, 218, 222))
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((cx - radius - 5, cy - radius - 5, cx + radius + 5, cy + radius + 5),
                 outline=(255, 255, 255), width=10)


def render_receipt_png(data: dict) -> bytes:
    """Render the 1080x2340 Lyft payment screenshot as PNG bytes."""
    image = Image.new("RGB", (WIDTH, HEIGHT), (255, 255, 255))
    draw = ImageDraw.Draw(image)

    _draw_status_bar(draw, data)

    # 顶部返回箭头 + Ride on 日期时间
    draw.line([(92, 170), (62, 190), (92, 210)], fill=INK, width=6, joint="curve")
    draw.line([(62, 190), (108, 190)], fill=INK, width=6)
    _draw_text(draw, (140, 152), f"Ride on {data['ride_date']}, {data['ride_time']}", 42, bold=True)
    draw.line([(0, 250), (WIDTH, 250)], fill=LINE, width=2)

    # Payment 标题与明细
    _draw_text(draw, (38, 290), "Payment", 92, bold=True)
    miles_text = f"{data['miles']:g}"
    _draw_text(draw, (38, 475), f"Lyft Standard fare ({miles_text} mi, {data['minutes']}m)", 40)
    _draw_right_text(draw, 1042, 475, f"${data['standard_fare']:.2f}", 40)
    _draw_text(draw, (38, 565), f"Wait time fee - {data['wait_minutes']} min {data['wait_seconds']} sec", 40)
    _draw_right_text(draw, 1042, 565, f"${data['wait_fee']:.2f}", 40)
    _draw_text(draw, (38, 655), "Promo applied", 40)
    _draw_right_text(draw, 1042, 655, f"-${abs(data['promo']):.2f}", 40)
    draw.line([(38, 725), (1042, 725)], fill=LINE, width=2)

    _draw_lyft_logo(draw, 38, 790)
    _draw_text(draw, (140, 795), "Lyft Cash", 40)
    _draw_right_text(draw, 1042, 793, f"${data['lyft_cash']:.2f}", 44, bold=True)
    draw.line([(38, 920), (1042, 920)], fill=LINE, width=2)

    _draw_text(draw, (38, 1008), "VISA", 34, bold=True, fill=VISA_BLUE)
    _draw_text(draw, (140, 1000), f"Visa *{data['visa_last4']}", 40)
    _draw_right_text(draw, 1042, 998, f"${data['visa_amount']:.2f}", 44, bold=True)
    draw.line([(38, 1120), (1042, 1120)], fill=LINE, width=2)

    _draw_text(draw, (38, 1180), "Total charge", 46, bold=True)
    _draw_right_text(draw, 1042, 1178, f"${data['total_charge']:.2f}", 48, bold=True)
    draw.line([(38, 1275), (1042, 1275)], fill=LINE, width=2)

    _draw_person_icon(draw, 46, 1335)
    _draw_text(draw, (140, 1332), "Personal", 40)
    _draw_text(draw, (140, 1392), f"Visa *{data['visa_last4']}", 32, fill=MUTED)
    _draw_chevron(draw, 995, 1342)
    _draw_text(draw, (38, 1480), "Your payment method has already been charged.", 31, fill=MUTED)
    _draw_text(draw, (38, 1528), "Changing profiles will not affect the payment method used.", 30, fill=MUTED)
    draw.line([(38, 1665), (1042, 1665)], fill=LINE, width=2)

    _draw_text(draw, (38, 1728), "Resend receipt to email", 40)
    _draw_chevron(draw, 995, 1736)
    draw.rectangle((0, 1830, WIDTH, 1866), fill=BAND)

    # Ride 区块
    _draw_text(draw, (38, 1890), "Ride", 92, bold=True)
    _draw_text(draw, (38, 2080), "Lyft Standard", 40)
    _draw_text(draw, (38, 2140), f"{data['driver_name']} · {data['car_model']}", 36)
    _draw_car(image, 600, 2025, 340, 180)
    _draw_avatar(image, 972, 2135, 72, data.get("avatar"))

    # Android 底部导航栏
    draw.rectangle((0, 2205, WIDTH, HEIGHT), fill=(0, 0, 0))
    for idx, x in enumerate((215, 230, 245)):
        draw.rounded_rectangle((x, 2255, x + 8, 2305), radius=3, fill=(255, 255, 255))
    draw.rounded_rectangle((500, 2250, 580, 2330), radius=14, outline=(255, 255, 255), width=7)
    draw.line([(870, 2255), (840, 2290), (870, 2325)], fill=(255, 255, 255), width=7, joint="curve")

    buf = io.BytesIO()
    image.save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf.getvalue()


def register_lyft_receipt_routes(app, api):
    def _allowed():
        return api["is_internal_user"]() and api["has_menu_permission"]("lyft_receipt")

    @app.get("/lyft-receipt")
    @api["login_required"]
    def lyft_receipt_page():
        if not _allowed():
            abort(403)
        return render_template("lyft_receipt.html")

    @app.post("/lyft-receipt/generate")
    @api["login_required"]
    def lyft_receipt_generate():
        if not _allowed():
            abort(403)
        data = build_receipt_data(request.form)
        png = render_receipt_png(data)
        filename = "Lyft_Receipt_{}_{}.png".format(
            data["ride_date"].replace("/", ""), data["visa_last4"]
        )
        attachment = request.args.get("download") == "1"
        return send_file(
            io.BytesIO(png), mimetype="image/png",
            as_attachment=attachment, download_name=filename,
        )
