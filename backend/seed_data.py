"""Seed 10 Jiang'an district cameras, >=36 alerts across #01-#09, and non-sensitive synthetic CCTV frames."""

import json
import math
import random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from backend.config import ALERT_SOURCES, DB_PATH, SCREENSHOT_DIR
from backend.database import get_conn, init_db, now_str, record_review_action

CAMERAS: List[Dict] = [
    {
        "camera_id": "CAM-JA-01",
        "name": "巴公房子广场北口",
        "zone": "一元街道·历史风貌区",
        "landmark": "巴公房子",
        "map_x": 565,
        "map_y": 305,
        "fov_angle": 215,
        "description": "网红打卡核心路口，覆盖广场人流与路口交汇处",
    },
    {
        "camera_id": "CAM-JA-02",
        "name": "黎黄陂路步行街中段",
        "zone": "一元街道·历史风貌区",
        "landmark": "黎黄陂路",
        "map_x": 475,
        "map_y": 255,
        "fov_angle": 145,
        "description": "历史步行街中段，重点监测非机动车穿行与大客流",
    },
    {
        "camera_id": "CAM-JA-03",
        "name": "江汉路步行街主入口",
        "zone": "大智街道·核心商圈",
        "landmark": "江汉路步行街",
        "map_x": 230,
        "map_y": 395,
        "fov_angle": 45,
        "description": "江汉路南端主入口，节假日客流密集监测点",
    },
    {
        "camera_id": "CAM-JA-04",
        "name": "江汉路地铁C口广场",
        "zone": "大智街道·核心商圈",
        "landmark": "江汉路站",
        "map_x": 295,
        "map_y": 340,
        "fov_angle": 120,
        "description": "地铁出入口换乘广场，监测跌倒与异常滞留",
    },
    {
        "camera_id": "CAM-JA-05",
        "name": "汉口江滩一元广场",
        "zone": "江滩沿线·观景区",
        "landmark": "汉口江滩",
        "map_x": 745,
        "map_y": 285,
        "fov_angle": 290,
        "description": "江滩亲水平台与主通道，监测客流聚集与夜间秩序",
    },
    {
        "camera_id": "CAM-JA-06",
        "name": "吉庆民俗街牌坊",
        "zone": "大智街道·夜市商圈",
        "landmark": "吉庆街",
        "map_x": 350,
        "map_y": 235,
        "fov_angle": 180,
        "description": "夜间餐饮密集区，监测肢体冲突与聚集风险",
    },
    {
        "camera_id": "CAM-JA-07",
        "name": "循礼门商圈天桥下",
        "zone": "车站街道·交通枢纽",
        "landmark": "循礼门",
        "map_x": 195,
        "map_y": 215,
        "fov_angle": 90,
        "description": "交通换乘节点，监测禁行区穿行与外观轨迹联动",
    },
    {
        "camera_id": "CAM-JA-08",
        "name": "武汉天地广场中心",
        "zone": "永清街道·商业综合体",
        "landmark": "武汉天地",
        "map_x": 695,
        "map_y": 145,
        "fov_angle": 200,
        "description": "开放式商业广场，监测大客流与异常遗留包裹",
    },
    {
        "camera_id": "CAM-JA-09",
        "name": "咸安坊历史街区东门",
        "zone": "一元街道·文旅街区",
        "landmark": "咸安坊",
        "map_x": 420,
        "map_y": 350,
        "fov_angle": 310,
        "description": "文旅街区出入口，监测客流与语义检索联动点位",
    },
    {
        "camera_id": "CAM-JA-10",
        "name": "中山大道大智路口",
        "zone": "大智街道·主干道",
        "landmark": "大智路",
        "map_x": 400,
        "map_y": 165,
        "fov_angle": 165,
        "description": "主干道十字路口，监测车流穿行与跨点位轨迹",
    },
]


def _load_font(size: int) -> ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _draw_privacy_silhouette(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    scale: float = 1.0,
    color: Tuple[int, int, int] = (148, 163, 184),
    fallen: bool = False,
) -> Tuple[int, int, int, int]:
    """Draw a purely abstract geometric person silhouette with explicit privacy head mask (ZERO faces)."""
    if fallen:
        w = int(68 * scale)
        h = int(26 * scale)
        x0, y0 = cx - w // 2, cy - h // 2
        draw.rounded_rectangle([x0 + 18, y0 + 4, x0 + w, y0 + h - 4], radius=8, fill=color)
        # Pixelated / masked head block
        draw.rectangle([x0, y0 + 2, x0 + 18, y0 + 20], fill=(71, 85, 105), outline=(226, 232, 240), width=1)
        return (x0 - 6, y0 - 6, x0 + w + 6, y0 + h + 6)

    head_r = int(8 * scale)
    body_w = int(22 * scale)
    body_h = int(34 * scale)
    leg_h = int(24 * scale)
    # Torso & legs (abstract)
    draw.rounded_rectangle(
        [cx - body_w // 2, cy - body_h // 2, cx + body_w // 2, cy + body_h // 2],
        radius=6,
        fill=color,
    )
    draw.rectangle([cx - body_w // 2 + 2, cy + body_h // 2, cx - 2, cy + body_h // 2 + leg_h], fill=color)
    draw.rectangle([cx + 2, cy + body_h // 2, cx + body_w // 2 - 2, cy + body_h // 2 + leg_h], fill=color)
    # Privacy mosaic head block (explicitly NO face features)
    hx0, hy0 = cx - head_r, cy - body_h // 2 - head_r * 2 - 2
    hx1, hy1 = cx + head_r, cy - body_h // 2 - 2
    draw.rectangle([hx0, hy0, hx1, hy1], fill=(51, 65, 85), outline=(203, 213, 225), width=1)
    # Mosaic grid lines over head
    mx = (hx0 + hx1) // 2
    my = (hy0 + hy1) // 2
    draw.line([(mx, hy0), (mx, hy1)], fill=(100, 116, 139), width=1)
    draw.line([(hx0, my), (hx1, my)], fill=(100, 116, 139), width=1)
    return (
        cx - body_w // 2 - 8,
        hy0 - 6,
        cx + body_w // 2 + 8,
        cy + body_h // 2 + leg_h + 6,
    )


def generate_alert_screenshot(
    alert_id: str,
    source_code: str,
    camera_id: str,
    camera_name: str,
    title: str,
    triggered_at: str,
    confidence: float,
    output_dir: Optional[Path] = None,
) -> str:
    """Generate a non-sensitive synthetic CCTV prompt screenshot (640x360) and return filename."""
    target_dir = output_dir or SCREENSHOT_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{alert_id}.png"
    out_path = target_dir / filename

    rng = random.Random(alert_id)
    src = ALERT_SOURCES.get(source_code, ALERT_SOURCES["01"])
    accent = _hex_to_rgb(src["color"])

    w, h = 640, 360
    img = Image.new("RGB", (w, h), (15, 23, 42))
    draw = ImageDraw.Draw(img, "RGBA")

    # Background street perspective grid (synthetic surveillance scene)
    draw.rectangle([0, 0, w, 125], fill=(22, 33, 55))
    draw.polygon([(0, 125), (w, 125), (w, h), (0, h)], fill=(30, 41, 59))
    # Road / walkway trapezoid
    draw.polygon([(170, 125), (470, 125), (610, h), (30, h)], fill=(38, 50, 71))
    # Building outlines in background
    for bx in range(15, 620, 72):
        bh = rng.randint(45, 92)
        draw.rectangle([bx, 125 - bh, bx + 58, 125], fill=(28, 41, 66), outline=(51, 65, 85), width=1)
        for wy in range(125 - bh + 10, 115, 16):
            for wx in range(bx + 8, bx + 50, 16):
                lit = (71, 85, 105) if rng.random() > 0.35 else (234, 179, 8, 110)
                draw.rectangle([wx, wy, wx + 8, wy + 8], fill=lit)
    # Perspective ground lines
    for i in range(-3, 4):
        draw.line([(320 + i * 42, 125), (320 + i * 115, h)], fill=(51, 65, 85, 140), width=1)
    for gy in (155, 195, 245, 305):
        draw.line([(0, gy), (w, gy)], fill=(51, 65, 85, 110), width=1)

    font_sm = _load_font(13)
    font_md = _load_font(15)
    font_xs = _load_font(11)

    # Source-specific synthetic visual overlay (non-sensitive abstract geometry)
    if source_code == "01":
        # Crowd density heatmap zone + multiple silhouettes
        draw.polygon([(120, 175), (520, 175), (565, 315), (75, 315)], fill=(*accent, 55), outline=(*accent, 220))
        for _ in range(16):
            px = rng.randint(135, 505)
            py = rng.randint(195, 290)
            _draw_privacy_silhouette(draw, px, py, scale=0.68, color=(148, 163, 184))
        draw.rectangle([115, 168, 525, 322], outline=(*accent, 240), width=2)
        draw.rectangle([115, 146, 330, 168], fill=(*accent, 220))
        draw.text((122, 150), f"客流密度提示 ROI · 估算密度偏高", fill=(255, 255, 255), font=font_xs)

    elif source_code == "02":
        # Restricted pedestrian zone + abstract vehicle box crossing line
        draw.polygon([(90, 210), (550, 210), (595, 330), (45, 330)], fill=(234, 179, 8, 40), outline=(234, 179, 8, 220))
        vx, vy = 320, 255
        draw.rounded_rectangle([vx - 46, vy - 20, vx + 46, vy + 22], radius=8, fill=(100, 116, 139), outline=(248, 250, 252), width=2)
        draw.rectangle([vx - 54, vy - 28, vx + 54, vy + 30], outline=(*accent, 245), width=2)
        draw.line([(vx - 90, vy), (vx - 56, vy)], fill=(*accent, 240), width=3)
        draw.rectangle([vx - 54, vy - 48, vx + 115, vy - 28], fill=(*accent, 225))
        draw.text((vx - 48, vy - 45), "禁行区穿行提示 · 车牌已脱敏", fill=(15, 23, 42), font=font_xs)

    elif source_code == "03":
        # Fallen silhouette + posture alert bbox
        bbox = _draw_privacy_silhouette(draw, 325, 268, scale=1.25, color=(190, 200, 215), fallen=True)
        _draw_privacy_silhouette(draw, 210, 225, scale=0.85, color=(148, 163, 184))
        draw.rectangle(bbox, outline=(*accent, 250), width=3)
        draw.rectangle([bbox[0], bbox[1] - 22, bbox[0] + 165, bbox[1]], fill=(*accent, 230))
        draw.text((bbox[0] + 6, bbox[1] - 19), "姿态突变/跌倒提示 · 待救助核查", fill=(255, 255, 255), font=font_xs)

    elif source_code == "04":
        # Intense physical tussle (2-3 overlapping silhouettes + motion vectors)
        b1 = _draw_privacy_silhouette(draw, 290, 238, scale=1.0, color=(180, 195, 215))
        b2 = _draw_privacy_silhouette(draw, 342, 242, scale=1.0, color=(155, 170, 195))
        union = (min(b1[0], b2[0]) - 10, min(b1[1], b2[1]) - 8, max(b1[2], b2[2]) + 10, max(b1[3], b2[3]) + 8)
        draw.rectangle(union, outline=(*accent, 250), width=3)
        for ang in range(0, 360, 45):
            rad = math.radians(ang)
            draw.line(
                [(316 + int(22 * math.cos(rad)), 235 + int(22 * math.sin(rad))),
                 (316 + int(42 * math.cos(rad)), 235 + int(42 * math.sin(rad)))],
                fill=(*accent, 220),
                width=2,
            )
        draw.rectangle([union[0], union[1] - 22, union[0] + 175, union[1]], fill=(*accent, 230))
        draw.text((union[0] + 6, union[1] - 19), "剧烈肢体动作提示 · 请人工研判", fill=(255, 255, 255), font=font_xs)

    elif source_code == "05":
        # Abnormal gathering cluster circle
        draw.ellipse([205, 175, 435, 315], fill=(*accent, 50), outline=(*accent, 230), width=2)
        for idx in range(9):
            ang = idx * (2 * math.pi / 9)
            px = 320 + int(68 * math.cos(ang))
            py = 242 + int(34 * math.sin(ang))
            _draw_privacy_silhouette(draw, px, py, scale=0.72, color=(160, 174, 192))
        draw.rectangle([205, 153, 395, 175], fill=(*accent, 225))
        draw.text((212, 156), "局部快速聚集提示 · 集群密度上升", fill=(15, 23, 42), font=font_xs)

    elif source_code == "06":
        # Long bar / knife-like object outline (abstract geometric bar)
        bbox = _draw_privacy_silhouette(draw, 315, 240, scale=1.05, color=(160, 174, 192))
        # Highlighted long narrow object region next to hand
        obj_box = (340, 222, 398, 254)
        draw.line([(346, 246), (390, 228)], fill=(248, 250, 252), width=4)
        draw.rectangle(obj_box, outline=(*accent, 255), width=3)
        draw.rectangle([bbox[0], bbox[1], bbox[2], bbox[3]], outline=(248, 113, 113, 160), width=1)
        draw.rectangle([obj_box[0] - 25, obj_box[1] - 22, obj_box[0] + 155, obj_box[1]], fill=(*accent, 235))
        draw.text((obj_box[0] - 20, obj_box[1] - 19), "疑似长条利器提示 · 须人工复核", fill=(255, 255, 255), font=font_xs)

    elif source_code == "07":
        # Cross-camera appearance trajectory (non-biometric clothing color block + path arrows)
        pts = [(120, 275), (235, 250), (350, 232), (485, 215)]
        draw.line(pts, fill=(*accent, 230), width=3)
        for i, (px, py) in enumerate(pts):
            draw.ellipse([px - 6, py - 6, px + 6, py + 6], fill=(*accent, 255), outline=(255, 255, 255), width=2)
        bbox = _draw_privacy_silhouette(draw, 485, 225, scale=0.95, color=(56, 189, 248))
        draw.rectangle(bbox, outline=(*accent, 245), width=2)
        draw.rectangle([115, 160, 385, 182], fill=(*accent, 225))
        draw.text((122, 163), "跨点位外观关联提示（蓝上衣·非人脸）", fill=(255, 255, 255), font=font_xs)

    elif source_code == "08":
        # Oversized unattended/carried package outline (default-off module)
        _draw_privacy_silhouette(draw, 255, 235, scale=0.9, color=(148, 163, 184))
        pkg = (335, 238, 430, 305)
        draw.rounded_rectangle(pkg, radius=6, fill=(109, 40, 217, 130), outline=(*accent, 250), width=3)
        draw.rectangle([pkg[0] - 15, pkg[1] - 22, pkg[0] + 175, pkg[1]], fill=(*accent, 230))
        draw.text((pkg[0] - 10, pkg[1] - 19), "超大包裹形态提示 · 模块可开关", fill=(255, 255, 255), font=font_xs)

    else:  # "09"
        # One-sentence natural language capture retrieval hit (non-PII appearance match)
        bbox = _draw_privacy_silhouette(draw, 330, 235, scale=1.0, color=(250, 204, 21))
        draw.rectangle(bbox, outline=(*accent, 250), width=3)
        draw.rectangle([bbox[0] - 35, bbox[1] - 24, bbox[0] + 205, bbox[1] - 2], fill=(*accent, 230))
        draw.text((bbox[0] - 29, bbox[1] - 21), "语义抓拍命中提示 · 仅外观特征匹配", fill=(15, 23, 42), font=font_xs)

    # Top CCTV OSD bar
    draw.rectangle([0, 0, w, 34], fill=(15, 23, 42, 225))
    draw.rectangle([10, 8, 18, 26], fill=(*accent, 255))
    draw.text((26, 9), f"{camera_id} | {camera_name} | {src['short_name']}", fill=(241, 245, 249), font=font_md)
    draw.text((465, 10), f"置信度 {int(confidence * 100)}%", fill=(226, 232, 240), font=font_sm)

    # Bottom compliance & timestamp bar
    draw.rectangle([0, h - 32, w, h], fill=(15, 23, 42, 230))
    draw.text((12, h - 24), f"{triggered_at}  |  提示参考帧（已脱敏 · 零人脸 · 需人工复核）", fill=(148, 163, 184), font=font_xs)
    draw.text((w - 115, h - 24), f"ID: {alert_id}", fill=(203, 213, 225), font=font_xs)

    img.save(out_path, format="PNG")
    return filename


def _build_seed_alerts(base_date: datetime) -> List[Dict]:
    """Build 36 realistic alerts across #01-#09 (30 today + 6 yesterday)."""
    today_str = base_date.strftime("%Y-%m-%d")
    yest_str = (base_date - timedelta(days=1)).strftime("%Y-%m-%d")

    # (source_code, camera_id, title, summary, severity, confidence, time_hm, date_str, status, review_steps)
    specs = [
        # --- Today's 30 alerts covering #01-#09 ---
        ("01", "CAM-JA-01", "巴公房子广场瞬时客流偏高", "广场北口聚集打卡游客增多，估算局部密度接近黄色提示阈值，建议关注疏导。", "high", 0.91, "08:42:15", today_str, "resolved",
         [("confirmed", "ZB-01", "视频核查确认北口排队较长", "已通知一元所步巡组到场拉设引导带", 3),
          ("resolved", "ZB-01", "现场疏导完毕，密度回落正常", "已完成分流引导", 14)]),
        ("02", "CAM-JA-02", "黎黄陂路步行街电动车穿行", "步行街禁行时段检测到两轮电动车沿石板路穿行，提示人工复核劝导。", "medium", 0.87, "08:55:40", today_str, "resolved",
         [("confirmed", "ZB-01", "画面确认为外卖电动车抄近道", "已呼叫街面保安拦截劝离", 4),
          ("resolved", "ZB-01", "车辆已推离步行街", "劝离闭环", 11)]),
        ("03", "CAM-JA-04", "江汉路地铁C口行人疑似跌倒", "出站口台阶附近检测到人员姿态骤降并滞留超 8 秒，提示核查是否需要救助。", "high", 0.89, "09:12:08", today_str, "resolved",
         [("confirmed", "ZB-02", "确认一名老人滑倒，旁人正在搀扶", "已联动站口执勤辅警与地铁站务到场", 2),
          ("resolved", "ZB-02", "老人无大碍已由家属接回", "民生救助完成", 16)]),
        ("05", "CAM-JA-03", "江汉路主入口短时围观聚集", "主入口处因街头拍摄活动出现 15 余人短时围观，提示关注通行秩序。", "medium", 0.83, "09:28:33", today_str, "false_positive",
         [("false_positive", "ZB-02", "复核系旅行团集合点名，通道畅通无异常", "无需派警", 3)]),
        ("07", "CAM-JA-10", "跨点位外观轨迹关联提示", "大智路口与黎黄陂路点位在 6 分钟内连续出现相似蓝色防晒衣+白色双肩包外观轨迹（非人脸）。", "low", 0.78, "09:44:19", today_str, "confirmed",
         [("confirmed", "ZB-01", "已核对外观特征与寻物求助描述一致，持续关注后续点位", "同步路面巡逻留意失主物品", 5)]),
        ("06", "CAM-JA-06", "吉庆街牌坊疑似长条金属物", "画面右下角检测到疑似长条金属反光物品，须值班员立即人工复核。", "high", 0.84, "10:05:11", today_str, "false_positive",
         [("false_positive", "ZB-01", "放大复核系商户搬运不锈钢拖把杆，非管制刀具", "误报归档，已记录场景样本", 2)]),
        ("09", "CAM-JA-09", "一句话检索命中：黄色雨衣推童车", "值班员检索“黄色雨衣 推婴儿车 东门”命中咸安坊东门 10:11 抓拍帧（零人脸匹配）。", "low", 0.86, "10:15:02", today_str, "resolved",
         [("confirmed", "ZB-02", "确认系走散幼童家属求助线索画面", "已通报执勤点协助汇合", 3),
          ("resolved", "ZB-02", "家属已在东门执勤亭顺利团聚", "检索闭环", 9)]),
        ("01", "CAM-JA-03", "江汉路步行街客流快速攀升", "上午商业客流集中涌入，主入口人流速度放缓，提示加强秩序观察。", "medium", 0.88, "10:36:45", today_str, "confirmed",
         [("confirmed", "ZB-02", "客流上升明显，已开启高点轮巡观察", "通知步行街网格员加强值守", 4)]),
        ("04", "CAM-JA-06", "吉庆街口疑似推搡争执", "两人在商铺门口出现明显手臂拉扯动作，提示值班员立即核查画面。", "high", 0.86, "10:52:20", today_str, "resolved",
         [("confirmed", "ZB-01", "确认为因摊位占道引发口角推搡", "已派吉庆街步巡民警 2 分钟到场劝解", 2),
          ("resolved", "ZB-01", "双方已调解并各自离开，现场恢复秩序", "治安调解闭环", 12)]),
        ("02", "CAM-JA-07", "循礼门天桥下非机动车道逆行", "辅道禁行方向检测到多辆电动车逆行穿行，提示关注通行安全。", "medium", 0.81, "11:08:50", today_str, "pending", []),
        ("08", "CAM-JA-08", "武汉天地广场疑似超大遗留箱包", "默认关闭模块测试提示：长椅旁检测到超尺寸黑色硬壳箱滞留超 15 分钟。", "medium", 0.79, "11:22:14", today_str, "pending", []),
        ("03", "CAM-JA-05", "汉口江滩亲水台阶人员滑倒", "江滩台阶区域检测到短时低姿态滞留，提示人工核查是否摔伤。", "high", 0.82, "11:40:05", today_str, "false_positive",
         [("false_positive", "ZB-02", "复核为游客蹲地系鞋带及拍照，已起身正常行走", "误报归档", 2)]),
        ("05", "CAM-JA-01", "巴公房子转角异常聚集提示", "主路口转角出现约 20 人停滞拍照，占用部分机动车道边缘。", "high", 0.90, "12:05:31", today_str, "confirmed",
         [("confirmed", "ZB-01", "已确认有游客站上路沿石拍照存在交通隐患", "已通过远程广播提醒并安排辅警劝导", 3)]),
        ("01", "CAM-JA-08", "武汉天地午间客流密度提示", "午间餐饮高峰期广场中心通行密度升高，提示关注。", "low", 0.77, "12:24:18", today_str, "resolved",
         [("confirmed", "ZB-03", "属正常午间用餐高峰，秩序良好", "物业保安已协助引导", 5),
          ("resolved", "ZB-03", "12:50 客流平稳分散", "常规闭环", 20)]),
        ("07", "CAM-JA-02", "跨点位外观轨迹：红帽黑背包", "黎黄陂路至咸安坊方向连续捕捉到红色棒球帽+黑色双肩包外观轨迹（零人脸）。", "low", 0.80, "12:48:09", today_str, "pending", []),
        ("02", "CAM-JA-03", "江汉路入口共享单车闯入步行区", "禁行抓拍线检测到 2 辆共享单车骑入步行街区域。", "medium", 0.85, "13:10:27", today_str, "resolved",
         [("confirmed", "ZB-03", "确认游客不熟悉禁行标识骑入", "执勤保安已上前提醒下车推行", 3),
          ("resolved", "ZB-03", "已规范停放至外围指定区", "闭环完成", 8)]),
        ("06", "CAM-JA-04", "江汉路地铁口疑似长条锐器轮廓", "安检外广场检测到手持长条反光物件轮廓，须立即人工复核。", "high", 0.88, "13:32:44", today_str, "pending", []),
        ("04", "CAM-JA-01", "巴公房子北口多人剧烈拉扯", "路口东侧出现 3 人肢体拉扯与推搡动作，提示立即人工研判。", "high", 0.91, "13:50:12", today_str, "pending", []),
        ("09", "CAM-JA-05", "一句话检索命中：白色长裙手提纸袋", "值班员输入“白色长裙 手提牛皮纸袋 江滩”命中一元广场 13:46 抓拍提示。", "low", 0.84, "14:04:39", today_str, "confirmed",
         [("confirmed", "ZB-01", "协助寻找遗失物品失主，外观吻合", "已联系江滩广播室播报", 4)]),
        ("05", "CAM-JA-09", "咸安坊东门突发围观聚集", "街区东门通道处出现十余人围观滞留，影响消防通道宽度。", "medium", 0.85, "14:19:55", today_str, "pending", []),
        ("03", "CAM-JA-02", "黎黄陂路老建筑门前人员跌倒", "石阶旁检测到人员突然倒地，提示值班员核查是否需要医疗协助。", "high", 0.92, "14:33:18", today_str, "pending", []),
        ("01", "CAM-JA-05", "汉口江滩一元广场客流持续走高", "午后临江观景平台游客密集，提示关注护栏沿线安全。", "medium", 0.86, "14:48:02", today_str, "pending", []),
        ("02", "CAM-JA-10", "大智路口禁行时段货车穿行", "中山大道大智路口检测到小型厢式货车驶入限行路段。", "medium", 0.89, "15:02:41", today_str, "confirmed",
         [("confirmed", "ZB-03", "核查确认属限行时段误入", "已同步交管网格核实引导绕行", 3)]),
        ("08", "CAM-JA-04", "地铁C口通道异常大件包裹提示", "默认关闭模块提示：出入口柱体旁出现超规纸箱与编织袋长时间放置。", "medium", 0.81, "15:16:22", today_str, "false_positive",
         [("false_positive", "ZB-03", "核查系地铁保洁临时放置物料箱，已贴作业标识", "误报归档", 4)]),
        ("06", "CAM-JA-07", "循礼门天桥下疑似长条器具提示", "人行道旁检测到疑似长条硬质器具挥动轨迹，请人工核查。", "high", 0.79, "15:28:10", today_str, "false_positive",
         [("false_positive", "ZB-01", "复核为园林工人携带修枝长剪作业", "误报归档", 3)]),
        ("04", "CAM-JA-03", "江汉路主入口疑似肢体冲突", "商铺门前人群中检测到剧烈推搡波动，提示立即查看实时画面。", "high", 0.87, "15:41:05", today_str, "pending", []),
        ("07", "CAM-JA-09", "跨点位外观轨迹：灰卫衣橙色行李箱", "咸安坊至巴公房子方向检测到灰色卫衣+橙色行李箱连续轨迹提示（非生物特征）。", "low", 0.83, "15:52:47", today_str, "resolved",
         [("confirmed", "ZB-02", "确认系求助旅客遗失行李箱流向线索", "已联系沿途保洁与巡逻员协查", 4),
          ("resolved", "ZB-02", "行李箱在巴公房子服务驿站寻回", "民生闭环", 15)]),
        ("09", "CAM-JA-08", "一句话检索命中：荧光绿运动服骑平衡车", "值班员检索“荧光绿上衣 商业广场”命中武汉天地中心 16:01 抓拍帧。", "low", 0.88, "16:06:14", today_str, "pending", []),
        ("05", "CAM-JA-06", "吉庆街傍晚摊位前异常聚集", "傍晚夜市开市前摊位口人群快速聚拢，提示关注秩序。", "medium", 0.84, "16:18:30", today_str, "pending", []),
        ("01", "CAM-JA-01", "巴公房子广场傍晚客流再迎高峰", "日落前拍照客流叠加下班人流，北口密度指标再次触发提示。", "high", 0.93, "16:31:50", today_str, "pending", []),

        # --- Yesterday's 6 alerts (for historical date report testing) ---
        ("01", "CAM-JA-01", "昨日巴公房子大客流提示", "昨日午后打卡高峰客流密度超阈值，已通过人工复核并疏导。", "high", 0.90, "14:20:00", yest_str, "resolved",
         [("confirmed", "ZB-01", "确认客流高峰", "增派步巡疏导", 3),
          ("resolved", "ZB-01", "客流恢复平稳", "疏导闭环", 18)]),
        ("02", "CAM-JA-02", "昨日黎黄陂路禁行穿行提示", "电动车穿行步行街提示，已劝离。", "medium", 0.84, "15:10:00", yest_str, "resolved",
         [("confirmed", "ZB-02", "确认为禁行穿行", "保安劝离", 4),
          ("resolved", "ZB-02", "已驶离禁行区", "闭环", 9)]),
        ("03", "CAM-JA-04", "昨日地铁口跌倒提示", "乘客提重物踉跄蹲地，复核无大碍。", "high", 0.81, "16:05:00", yest_str, "false_positive",
         [("false_positive", "ZB-02", "复核系蹲下整理行李，非跌倒", "误报归档", 2)]),
        ("04", "CAM-JA-06", "昨日吉庆街口推搡提示", "夜市餐桌纠纷引发推搡，已及时调解。", "high", 0.88, "19:30:00", yest_str, "resolved",
         [("confirmed", "ZB-01", "确认发生肢体推搡", "步巡民警 3 分钟到场", 2),
          ("resolved", "ZB-01", "双方和解离场", "治安闭环", 15)]),
        ("05", "CAM-JA-03", "昨日江汉路聚集提示", "街头表演引发短时围观。", "medium", 0.82, "20:15:00", yest_str, "resolved",
         [("confirmed", "ZB-03", "确认通道局部拥堵", "网格员协助疏散", 3),
          ("resolved", "ZB-03", "人群有序散开", "闭环", 10)]),
        ("06", "CAM-JA-07", "昨日循礼门疑似长条物提示", "核查系行人携带折叠长柄雨伞。", "high", 0.76, "21:00:00", yest_str, "false_positive",
         [("false_positive", "ZB-03", "放大核查为长柄伞，误报", "归档", 2)]),
    ]

    records = []
    for idx, sp in enumerate(specs, start=1):
        (
            source_code,
            camera_id,
            title,
            summary,
            severity,
            confidence,
            time_hm,
            date_str,
            final_status,
            review_steps,
        ) = sp
        alert_id = f"ALT-{date_str.replace('-', '')}-{idx:03d}"
        triggered_at = f"{date_str} {time_hm}"
        records.append(
            {
                "alert_id": alert_id,
                "source_code": source_code,
                "source_name": ALERT_SOURCES[source_code]["name"],
                "camera_id": camera_id,
                "title": title,
                "summary": summary,
                "severity": severity,
                "confidence": confidence,
                "triggered_at": triggered_at,
                "final_status": final_status,
                "review_steps": review_steps,
                "metadata": {
                    "module": f"#{source_code}",
                    "privacy_mask": "head_mosaic_enabled",
                    "face_recognition": False,
                    "auto_disposition": False,
                },
            }
        )
    return records


def seed_database(db_path: Optional[Path] = None, force_screenshots: bool = False) -> Dict[str, int]:
    """Initialize DB and seed cameras, >=36 alerts, audit logs, and synthetic screenshots if empty."""
    init_db(db_path)
    ts = now_str()
    cam_map = {c["camera_id"]: c for c in CAMERAS}

    with get_conn(db_path) as conn:
        for cam in CAMERAS:
            conn.execute(
                """
                INSERT OR IGNORE INTO cameras(
                    camera_id, name, zone, landmark, map_x, map_y, status, fov_angle, description, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'online', ?, ?, ?)
                """,
                (
                    cam["camera_id"],
                    cam["name"],
                    cam["zone"],
                    cam["landmark"],
                    cam["map_x"],
                    cam["map_y"],
                    cam["fov_angle"],
                    cam["description"],
                    ts,
                ),
            )
        existing_alerts = conn.execute("SELECT COUNT(*) AS cnt FROM alerts").fetchone()["cnt"]

    if existing_alerts > 0 and not force_screenshots:
        return {"cameras": len(CAMERAS), "alerts_seeded": 0, "existing_alerts": existing_alerts}

    records = _build_seed_alerts(datetime.now())
    seeded_count = 0

    for rec in records:
        cam = cam_map[rec["camera_id"]]
        img_name = generate_alert_screenshot(
            alert_id=rec["alert_id"],
            source_code=rec["source_code"],
            camera_id=rec["camera_id"],
            camera_name=cam["name"],
            title=rec["title"],
            triggered_at=rec["triggered_at"],
            confidence=rec["confidence"],
        )
        screenshot_url = f"/screenshots/{img_name}"

        with get_conn(db_path) as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO alerts(
                    alert_id, source_code, source_name, camera_id, title, summary,
                    severity, confidence, status, screenshot_path, triggered_at,
                    metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
                """,
                (
                    rec["alert_id"],
                    rec["source_code"],
                    rec["source_name"],
                    rec["camera_id"],
                    rec["title"],
                    rec["summary"],
                    rec["severity"],
                    rec["confidence"],
                    screenshot_url,
                    rec["triggered_at"],
                    json.dumps(rec["metadata"], ensure_ascii=False),
                    rec["triggered_at"],
                    rec["triggered_at"],
                ),
            )
            inserted = cur.rowcount > 0

        if inserted:
            seeded_count += 1
            base_dt = datetime.strptime(rec["triggered_at"], "%Y-%m-%d %H:%M:%S")
            for to_status, op_id, note, measure, offset_min in rec["review_steps"]:
                acted_dt = (base_dt + timedelta(minutes=offset_min)).strftime("%Y-%m-%d %H:%M:%S")
                record_review_action(
                    alert_id=rec["alert_id"],
                    to_status=to_status,
                    operator_id=op_id,
                    note=note,
                    disposal_measure=measure,
                    acted_at=acted_dt,
                    db_path=db_path,
                )

    return {"cameras": len(CAMERAS), "alerts_seeded": seeded_count, "existing_alerts": existing_alerts}


if __name__ == "__main__":
    res = seed_database(force_screenshots=True)
    print(f"Seed complete: {res}")
