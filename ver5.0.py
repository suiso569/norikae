import asyncio
import base64
import glob
import json
import math

import matplotlib.font_manager as fm
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import networkx as nx
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from matplotlib.lines import Line2D

try:
    import edge_tts
    HAS_EDGE_TTS = True
except ImportError:
    HAS_EDGE_TTS = False

st.set_page_config(page_title="水素鉄道 総合案内システム", page_icon="🚆", layout="wide")


# ==========================================
# 0. 日本語フォント設定（Streamlit Cloud豆腐対策）
# ==========================================
def setup_japanese_font():
    try:
        import matplotlib_fontja  # noqa: F401
        plt.rcParams["axes.unicode_minus"] = False
        return
    except ImportError:
        pass

    font_patterns = [
        "/usr/share/fonts/**/ipaexg*.ttf",
        "/usr/share/fonts/**/ipag*.ttf",
        "/usr/share/fonts/**/NotoSansCJK*.ttc",
        "/usr/share/fonts/**/NotoSansJP*.otf",
        "/usr/share/fonts/**/VL-Gothic*.ttf",
    ]
    found_names = []
    for pattern in font_patterns:
        for path in glob.glob(pattern, recursive=True):
            try:
                fm.fontManager.addfont(path)
                prop = fm.FontProperties(fname=path)
                name = prop.get_name()
                if name and name not in found_names:
                    found_names.append(name)
            except Exception:
                continue

    fallback_fonts = [
        "IPAexGothic", "IPAGothic", "Noto Sans CJK JP", "Meiryo", "Yu Gothic",
        "MS Gothic", "Hiragino Sans", "Hiragino Kaku Gothic ProN", "VL Gothic", "DejaVu Sans"
    ]
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = found_names + fallback_fonts
    plt.rcParams["axes.unicode_minus"] = False


setup_japanese_font()


# ==========================================
# 1. 路線・駅名・施設・座標・ナンバリングデータ (ver5.9)
# ==========================================
BLOCKS_PER_SEC = 8


def get_station_kana():
    return {
        "一ノ瀬": "いちのせ", "境港": "さかいみなと", "谷上町": "たにかみちょう", "第1拠点": "だいいちきょてん",
        "晴海坂": "はるみざか", "滝沢": "たきさわ", "終宮": "ついのみや", "新蒼海宮": "しんそうかいぐう",
        "蒼海宮": "そうかいぐう", "雪境": "ゆきざかい", "氷見峰": "ひみね", "深淵口": "しんえんぐち",
        "荒山村": "あらやまむら", "桜町一丁目": "さくらまちいっちょうめ",
        "谷上三丁目": "たにかみさんちょうめ", "白浜崎": "しらはまざき", "砂炭江": "さずみえ",
        "霧ヶ峰": "きりがみね", "霧ヶ峰湖": "きりがみねこ", "東都": "とうと", "風見野": "かざみの",
        "北茜ヶ原": "きたあかねがはら", "茜ヶ原": "あかねがはら", "桜坂": "さくらざか",
        "緑山": "みどりやま", "旭ヶ丘": "あさひがおか", "亀浜": "かめはま", "西霧ヶ峰": "にしきりがみね",
        "新都町": "しんみやこまち", "七瀬": "ななせ", "前哨基地": "ぜんしょうきち", "朝凪": "あさなぎ",
        "速見": "はやみ", "南新都町": "みなみしんみやこまち", "朝凪南": "あさなぎみなみ",
        "東晴海坂": "ひがしはるみざか", "南部海岸": "なんぶかいがん", "ポータルシティ": "ぽーたるしてぃ",
        "坂柳": "さかやなぎ"
    }


def get_facilities():
    return {
        "一ノ瀬": "たかのり拠点",
        "境港": "ブランチマイニング場",
        "谷上町": "初拠点付近",
        "桜町一丁目": "初期スポーン地点最寄り",
        "荒山村": "村人交易所",
        "東晴海坂": "天空トラップ",
        "終宮": "エンドポータル最寄り駅",
        "新蒼海宮": "吉岡拠点",
        "蒼海宮": "ガーディアントラップ",
        "深淵口": "古代都市最寄り駅",
        "亀浜": "霧ヶ峰空港, 竹製造機, 第二拠点中心部",
        "霧ヶ峰": "羊毛製造機",
        "霧ヶ峰湖": "畑, 牧場",
        "茜ヶ原": "メサ最寄り駅",
        "前哨基地": "前哨基地最寄り駅",
        "朝凪": "第3拠点周辺",
        "ポータルシティ": "ネザー要塞最寄り駅"
    }


LINES_STATIONS = {
    "中央線": ["一ノ瀬", "境港", "谷上町", "第1拠点", "晴海坂", "滝沢", "終宮", "新蒼海宮", "蒼海宮"],
    "桜町線(各停)": ["荒山村", "桜町一丁目", "谷上三丁目", "白浜崎", "砂炭江", "霧ヶ峰", "霧ヶ峰湖", "東都", "風見野", "北茜ヶ原", "茜ヶ原"],
    "桜町線(快速)": ["荒山村", "谷上三丁目", "霧ヶ峰", "東都", "茜ヶ原", "南部海岸", "ポータルシティ"],
    "東西線": ["一ノ瀬", "桜坂", "緑山", "旭ヶ丘", "霧ヶ峰", "亀浜"],
    "南北線": ["西霧ヶ峰", "新都町", "七瀬", "前哨基地"],
    "霧ヶ峰線": ["深淵口", "氷見峰", "雪境", "蒼海宮", "亀浜", "西霧ヶ峰", "南新都町", "霧ヶ峰湖", "東都", "風見野"],
    "南辺線": ["風見野", "前哨基地"],
    "新都心線": ["終宮", "亀浜", "新都町", "朝凪", "東都"],
    "中央都市線": ["速見", "霧ヶ峰", "西霧ヶ峰", "南新都町", "朝凪南", "朝凪"],
    "東都線": ["東都", "朝凪", "七瀬", "坂柳"],
    "中央新幹線": ["白浜崎", "新蒼海宮"],
    "晴海坂線": ["砂炭江", "晴海坂", "東晴海坂"]
}

SAKURAMACHI_ALL_STATIONS = LINES_STATIONS["桜町線(各停)"] + ["南部海岸", "ポータルシティ"]


def get_line_colors():
    return {
        "中央線": "#FF8C00",
        "桜町線(各停)": "#FF69B4",
        "桜町線(快速)": "#FF1493",
        "東西線": "#00BFFF",
        "南北線": "#1E90FF",
        "霧ヶ峰線": "#E60012",
        "南辺線": "#8A2BE2",
        "新都心線": "#9C5221",
        "中央都市線": "#009944",
        "東都線": "#00B5AD",
        "中央新幹線": "#D4A017",
        "晴海坂線": "#7F8C8D"
    }


def get_lines_data():
    return {
        "中央線": [
            ("一ノ瀬", "境港", 46), ("境港", "谷上町", 30), ("谷上町", "第1拠点", 14),
            ("第1拠点", "晴海坂", 15), ("晴海坂", "滝沢", 45), ("滝沢", "終宮", 54),
            ("終宮", "新蒼海宮", 90), ("新蒼海宮", "蒼海宮", 51)
        ],
        "桜町線(各停)": [
            ("荒山村", "桜町一丁目", 48), ("桜町一丁目", "谷上三丁目", 16), ("谷上三丁目", "白浜崎", 28),
            ("白浜崎", "砂炭江", 66), ("砂炭江", "霧ヶ峰", 104), ("霧ヶ峰", "霧ヶ峰湖", 26),
            ("霧ヶ峰湖", "東都", 34), ("東都", "風見野", 34), ("風見野", "北茜ヶ原", 91), ("北茜ヶ原", "茜ヶ原", 56)
        ],
        "桜町線(快速)": [
            ("荒山村", "谷上三丁目", 55), ("谷上三丁目", "霧ヶ峰", 160), ("霧ヶ峰", "東都", 50),
            ("東都", "茜ヶ原", 170), ("茜ヶ原", "南部海岸", 120), ("南部海岸", "ポータルシティ", 70)
        ],
        "東西線": [
            ("一ノ瀬", "桜坂", 124), ("桜坂", "緑山", 92), ("緑山", "旭ヶ丘", 28),
            ("旭ヶ丘", "霧ヶ峰", 48), ("霧ヶ峰", "亀浜", 39)
        ],
        "南北線": [
            ("西霧ヶ峰", "新都町", 19), ("新都町", "七瀬", 48), ("七瀬", "前哨基地", 48)
        ],
        "霧ヶ峰線": [
            ("深淵口", "氷見峰", 72), ("氷見峰", "雪境", 70), ("雪境", "蒼海宮", 70),
            ("蒼海宮", "亀浜", 197), ("亀浜", "西霧ヶ峰", 22),
            ("西霧ヶ峰", "南新都町", 15), ("南新都町", "霧ヶ峰湖", 25),
            ("霧ヶ峰湖", "東都", 34), ("東都", "風見野", 34)
        ],
        "南辺線": [
            ("風見野", "前哨基地", 62)
        ],
        "新都心線": [
            ("終宮", "亀浜", 138), ("亀浜", "新都町", 27), ("新都町", "朝凪", 60), ("朝凪", "東都", 45)
        ],
        "中央都市線": [
            ("速見", "霧ヶ峰", 16), ("霧ヶ峰", "西霧ヶ峰", 13), ("西霧ヶ峰", "南新都町", 20),
            ("南新都町", "朝凪南", 20), ("朝凪南", "朝凪", 60)
        ],
        "東都線": [
            ("東都", "朝凪", 40), ("朝凪", "七瀬", 40), ("七瀬", "坂柳", 40)
        ],
        "中央新幹線": [
            ("白浜崎", "新蒼海宮", 44)
        ],
        "晴海坂線": [
            ("砂炭江", "晴海坂", 57), ("晴海坂", "東晴海坂", 25)
        ]
    }


def get_station_coords():
    """南新都町・新都町周辺の交差を解消した45度／90度オクトリニア座標"""
    return {
        # 中央線（東西メイン軸 y=22.8）
        "一ノ瀬": (0.0, 22.8), "境港": (2.4, 22.8), "谷上町": (4.8, 22.8),
        "第1拠点": (9.6, 22.8), "晴海坂": (12.2, 22.8), "滝沢": (14.8, 22.8),
        "終宮": (17.2, 22.8), "新蒼海宮": (19.8, 22.8), "蒼海宮": (22.6, 22.8),
        # 霧ヶ峰線北部・晴海坂線北部
        "雪境": (22.6, 25.4), "氷見峰": (22.6, 28.0), "深淵口": (22.6, 30.6),
        "東晴海坂": (12.2, 25.6),
        # 桜町線（南北メイン軸 x=7.0）
        "荒山村": (7.0, 27.4), "桜町一丁目": (7.0, 25.0), "谷上三丁目": (7.0, 21.2),
        "白浜崎": (7.0, 19.0), "砂炭江": (7.0, 16.4), "霧ヶ峰": (7.0, 13.6),
        "霧ヶ峰湖": (7.0, 9.0), "東都": (7.0, 5.4), "風見野": (7.0, 2.4),
        "北茜ヶ原": (7.0, 0.0), "茜ヶ原": (7.0, -2.4), "南部海岸": (7.0, -4.8),
        "ポータルシティ": (7.0, -7.2),
        # 西部・速見
        "桜坂": (0.0, 19.4), "緑山": (0.0, 16.6), "旭ヶ丘": (3.0, 13.6),
        "速見": (4.0, 16.2),
        # 中央〜南東エリア（無交差オクトリニア配置）
        "亀浜": (18.8, 13.6),
        "西霧ヶ峰": (11.6, 11.2),
        "南新都町": (11.6, 9.0),
        "新都町": (15.2, 9.0),
        "朝凪南": (11.6, 7.2),
        "朝凪": (13.4, 5.4),
        "七瀬": (17.6, 5.4),
        "坂柳": (21.0, 5.4),
        "前哨基地": (17.6, 2.4),
    }


LINE_CODES = {
    "中央線": "CH",
    "桜町線(各停)": "SK",
    "桜町線(快速)": "SK",
    "東西線": "TZ",
    "南北線": "NB",
    "霧ヶ峰線": "KG",
    "南辺線": "NH",
    "新都心線": "ST",
    "中央都市線": "CT",
    "東都線": "TT",
    "中央新幹線": "CS",
    "晴海坂線": "HZ",
}


def _num_to_en_speech(prefix: str, num_int: int) -> str:
    letters = " ".join(list(prefix))
    if num_int < 10:
        return f"{letters}, zero {num_int}"
    return f"{letters}, {num_int}"


def _build_station_numbers():
    table = {}
    sakura_map = {}
    for idx, sta in enumerate(SAKURAMACHI_ALL_STATIONS, start=1):
        num_str = f"{idx:02d}"
        sakura_map[sta] = {
            "prefix": "SK",
            "num": num_str,
            "code": f"SK-{num_str}",
            "speech": _num_to_en_speech("SK", idx),
        }
    table["桜町線(各停)"] = sakura_map
    table["桜町線(快速)"] = sakura_map

    for line_name, stas in LINES_STATIONS.items():
        if line_name in table:
            continue
        prefix = LINE_CODES.get(line_name, "SR")
        line_map = {}
        for idx, sta in enumerate(stas, start=1):
            num_str = f"{idx:02d}"
            line_map[sta] = {
                "prefix": prefix,
                "num": num_str,
                "code": f"{prefix}-{num_str}",
                "speech": _num_to_en_speech(prefix, idx),
            }
        table[line_name] = line_map
    return table


STATION_NUMBERS = _build_station_numbers()


def get_station_number(line_name: str, sta: str) -> dict:
    info = STATION_NUMBERS.get(line_name, {}).get(sta)
    if info:
        return info
    base_name = line_name.replace("(直通)", "").replace("(連絡直通)", "")
    info = STATION_NUMBERS.get(base_name, {}).get(sta)
    if info:
        return info
    fallback_line_map = {
        "晴海坂": "晴海坂線",
        "速見": "中央都市線",
        "砂炭江": "桜町線(各停)",
    }
    fb = fallback_line_map.get(sta)
    if fb and sta in STATION_NUMBERS.get(fb, {}):
        return STATION_NUMBERS[fb][sta]
    prefix = LINE_CODES.get(base_name, "SR")
    return {"prefix": prefix, "num": "00", "code": f"{prefix}-00", "speech": f"{prefix[0]} {prefix[1]}, zero"}


def get_direction(line_name, from_station, to_station):
    if line_name in LINES_STATIONS:
        stations = LINES_STATIONS[line_name]
        if from_station in stations and to_station in stations:
            idx_from = stations.index(from_station)
            idx_to = stations.index(to_station)
            return f"{stations[-1]}方面" if idx_to > idx_from else f"{stations[0]}方面"
    if "連絡" in line_name:
        return f"{to_station}方面"
    return ""


# ==========================================
# 2. 東京メトロ風 路線図描画関数（駅ナンバリング＆無交差オクトリニア）
# ==========================================
def _smooth_polyline(pts, radius=0.48, steps=10):
    """折れ線の各頂点を2次ベジェ曲線で滑らかに丸める"""
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1x, v1y = p0[0] - p1[0], p0[1] - p1[1]
        v2x, v2y = p2[0] - p1[0], p2[1] - p1[1]
        d1 = math.hypot(v1x, v1y)
        d2 = math.hypot(v2x, v2y)
        if d1 < 1e-6 or d2 < 1e-6:
            out.append(p1)
            continue
        r = min(radius, d1 * 0.42, d2 * 0.42)
        s_pt = (p1[0] + v1x / d1 * r, p1[1] + v1y / d1 * r)
        e_pt = (p1[0] + v2x / d2 * r, p1[1] + v2y / d2 * r)
        for k in range(steps + 1):
            t = k / steps
            mt = 1.0 - t
            qx = mt * mt * s_pt[0] + 2 * mt * t * p1[0] + t * t * e_pt[0]
            qy = mt * mt * s_pt[1] + 2 * mt * t * p1[1] + t * t * e_pt[1]
            out.append((qx, qy))
    out.append(pts[-1])
    return out


def _get_station_badge_list(sta: str, colors: dict) -> list[dict]:
    """駅に表示するナンバリングバッジ一覧を返す（桜町線の各停・快速はSKに統合）"""
    order = [
        "中央線", "桜町線(快速)", "桜町線(各停)", "東西線", "霧ヶ峰線",
        "南辺線", "中央都市線", "南北線", "新都心線", "東都線", "中央新幹線", "晴海坂線"
    ]
    badges = []
    seen_prefix = set()
    for line_name in order:
        if sta in LINES_STATIONS.get(line_name, []):
            num_info = get_station_number(line_name, sta)
            prefix = num_info["prefix"]
            if prefix in seen_prefix:
                continue
            seen_prefix.add(prefix)
            badges.append({
                "prefix": prefix,
                "num": num_info["num"],
                "color": colors.get(line_name, "#334155"),
            })
    return badges


def draw_railway_map(highlight_stations=None):
    coords = get_station_coords()
    colors = get_line_colors()
    facilities = get_facilities()

    fig, ax = plt.subplots(figsize=(20, 26), dpi=160)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FFFFFF")
    ax.set_aspect("equal", adjustable="box")

    def plot_route(pts, color, lw=7.2, ls="-", zorder=3, smooth_r=0.48):
        s_pts = _smooth_polyline(pts, radius=smooth_r) if smooth_r > 0 else pts
        xs = [p[0] for p in s_pts]
        ys = [p[1] for p in s_pts]
        if ls == "-":
            ax.plot(xs, ys, color="#FFFFFF", linewidth=lw + 2.6, linestyle="-",
                    solid_capstyle="round", solid_joinstyle="round", zorder=zorder - 0.1)
        ax.plot(xs, ys, color=color, linewidth=lw, linestyle=ls,
                solid_capstyle="round", solid_joinstyle="round", zorder=zorder)

    # 1) 全12路線＋連絡線（正確な45度／90度・平行無交差）
    # 中央線（オレンジ・水平）
    plot_route([(0.0, 22.8), (22.6, 22.8)], colors["中央線"], lw=7.6, zorder=4.2, smooth_r=0)

    # 桜町線(快速) & (各停)（ピンク2本平行・垂直）
    plot_route([(6.74, 27.4), (6.74, -7.2)], colors["桜町線(快速)"], lw=6.0, zorder=4.0, smooth_r=0)
    plot_route([(7.06, 27.4), (7.06, -2.4)], colors["桜町線(各停)"], lw=6.0, zorder=4.0, smooth_r=0)

    # 晴海坂線（グレー）
    plot_route(
        [(7.06, 16.4), (12.2, 16.4), (12.2, 22.8), (12.2, 25.6)],
        colors["晴海坂線"], lw=6.2, zorder=3.6, smooth_r=0.55
    )

    # 晴海坂⇔速見 連絡線（濃緑一点鎖線：晴海坂側から分岐し速見へ／砂炭江側へは非接続）
    plot_route(
        [(12.2, 19.0), (12.2, 18.6), (11.2, 17.8), (5.6, 17.8), (4.0, 16.2)],
        "#2E8B57", lw=4.8, ls="-.", zorder=3.5, smooth_r=0.45
    )

    # 中央新幹線（ゴールド破線：白浜崎⇔新蒼海宮）
    plot_route(
        [(7.06, 19.0), (19.8, 19.0), (19.8, 22.8)],
        colors["中央新幹線"], lw=5.4, ls="--", zorder=3.4, smooth_r=0.55
    )

    # 東西線（スカイブルー：一ノ瀬→桜坂→緑山→45°→旭ヶ丘→霧ヶ峰→亀浜）
    plot_route(
        [(0.0, 22.8), (0.0, 16.6), (3.0, 13.6), (7.0, 13.6), (18.8, 13.6)],
        colors["東西線"], lw=6.8, zorder=4.2, smooth_r=0.60
    )

    # 霧ヶ峰線（赤：深淵口〜蒼海宮〜亀浜下レーン〜45°〜西霧ヶ峰左レーン〜南新都町〜霧ヶ峰湖〜東都〜風見野）
    plot_route(
        [
            (22.6, 30.6), (22.6, 22.8), (22.6, 13.20), (18.8, 13.20),
            (13.4, 13.20), (11.40, 11.2), (11.40, 9.0),
            (7.38, 9.0), (7.38, 5.4), (7.38, 2.4)
        ],
        colors["霧ヶ峰線"], lw=6.6, zorder=4.3, smooth_r=0.50
    )

    # 南辺線（紫：風見野→前哨基地・霧ヶ峰線と直通）
    plot_route([(7.38, 2.4), (17.6, 2.4)], colors["南辺線"], lw=6.6, zorder=4.1, smooth_r=0)

    # 中央都市線（緑：速見→45°→霧ヶ峰→45°→西霧ヶ峰右レーン→南新都町→朝凪南→45°→朝凪）
    plot_route(
        [
            (4.0, 16.2), (6.6, 13.6), (7.0, 13.6), (9.4, 11.2),
            (11.80, 11.2), (11.80, 9.0), (11.80, 7.2), (13.4, 5.60)
        ],
        colors["中央都市線"], lw=6.4, zorder=4.0, smooth_r=0.45
    )

    # 南北線（青：西霧ヶ峰→45°→新都町→45°→七瀬→前哨基地）
    plot_route(
        [(11.80, 11.2), (13.0, 11.2), (15.2, 9.0), (17.6, 6.6), (17.6, 5.4), (17.6, 2.4)],
        colors["南北線"], lw=6.4, zorder=4.0, smooth_r=0.45
    )

    # 新都心線（茶：終宮→45°→亀浜→45°→新都町→45°→朝凪上レーン→東都上レーン）
    plot_route(
        [
            (17.2, 22.8), (17.2, 15.2), (18.8, 13.6), (18.8, 12.6),
            (15.2, 9.0), (15.2, 7.4), (13.4, 5.60), (7.0, 5.60)
        ],
        colors["新都心線"], lw=6.4, zorder=3.9, smooth_r=0.45
    )

    # 東都線（シアン：東都下レーン→朝凪下レーン→七瀬→坂柳）
    plot_route([(7.0, 5.20), (13.4, 5.20), (17.6, 5.20), (21.0, 5.20)],
               colors["東都線"], lw=6.6, zorder=4.1, smooth_r=0)

    # 徒歩連絡（東京メトロの乗換通路バー風）
    walk_paths = [
        [(4.8, 22.8), (5.4, 21.2), (7.0, 21.2)],  # 谷上町 ⇔ 谷上三丁目
        [(11.6, 9.0), (15.2, 9.0)],                # 南新都町 ⇔ 新都町
    ]
    for wp in walk_paths:
        s_wp = _smooth_polyline(wp, radius=0.35)
        wxs, wys = [p[0] for p in s_wp], [p[1] for p in s_wp]
        ax.plot(wxs, wys, color="#1E293B", linewidth=11.0, solid_capstyle="butt", zorder=5.0)
        ax.plot(wxs, wys, color="#E2E8F0", linewidth=6.6, solid_capstyle="butt", zorder=5.1)
        ax.plot(wxs, wys, color="#475569", linewidth=1.8, linestyle=":", zorder=5.2)

    # 2) 路線名ラベル（各路線に沿って路線カラーで配置）
    route_labels = [
        (3.6, 22.12, "中央線", colors["中央線"], 0),
        (13.5, 22.12, "中央線", colors["中央線"], 0),
        (1.0, 18.0, "東西線", colors["東西線"], 0),
        (15.2, 14.18, "東西線", colors["東西線"], 0),
        (21.6, 18.0, "霧ヶ峰線", colors["霧ヶ峰線"], 0),
        (9.3, 9.50, "霧ヶ峰線", colors["霧ヶ峰線"], 0),
        (12.5, 2.88, "南辺線（霧ヶ峰線直通）", colors["南辺線"], 0),
        (8.7, 12.6, "中央都市線", colors["中央都市線"], -45),
        (14.3, 10.7, "南北線", colors["南北線"], -45),
        (16.9, 8.1, "南北線", colors["南北線"], -45),
        (17.5, 10.6, "新都心線", colors["新都心線"], 45),
        (14.8, 6.4, "新都心線", colors["新都心線"], 45),
        (10.2, 4.65, "東都線", colors["東都線"], 0),
        (19.3, 4.65, "東都線", colors["東都線"], 0),
        (14.7, 19.48, "中央新幹線", colors["中央新幹線"], 0),
        (9.8, 15.92, "晴海坂線", colors["晴海坂線"], 0),
        (9.0, 18.22, "連絡線(晴海坂⇔速見)", "#2E8B57", 0),
        (13.4, 8.42, "徒歩連絡", "#475569", 0),
        (5.5, 20.68, "徒歩連絡", "#475569", 0),
    ]
    for lx, ly, ltxt, lcol, lrot in route_labels:
        ax.text(
            lx, ly, ltxt, fontsize=9.2, fontweight="bold", color=lcol,
            ha="center", va="center", rotation=lrot, zorder=7.5,
            bbox=dict(boxstyle="round,pad=0.14", fc="white", ec="none", alpha=0.86)
        )

    # 3) 東京メトロ風の駅ナンバリングバッジ＆乗換カプセル描画
    badge_w = 0.68
    badge_h = 0.78
    badge_gap = 0.11

    for sta, (x, y) in coords.items():
        badges = _get_station_badge_list(sta, colors)
        n_b = len(badges)
        is_transfer = n_b >= 2
        is_highlighted = bool(highlight_stations and sta in highlight_stations)

        total_w = n_b * badge_w + (n_b - 1) * badge_gap
        start_x = x - total_w / 2.0

        # 乗換駅：濃いグレー背景＋黒枠の角丸カプセル
        if is_transfer:
            pad_x, pad_y = 0.18, 0.16
            capsule = mpatches.FancyBboxPatch(
                (start_x - pad_x, y - badge_h / 2.0 - pad_y),
                total_w + pad_x * 2,
                badge_h + pad_y * 2,
                boxstyle="round,pad=0.02,rounding_size=0.24",
                facecolor="#FDE047" if is_highlighted else "#6E7781",
                edgecolor="#DC2626" if is_highlighted else "#1E293B",
                linewidth=2.8 if is_highlighted else 2.0,
                zorder=6.0,
            )
            ax.add_patch(capsule)

        # 個別ナンバリングバッジ（白背景＋路線カラー太枠＋上段記号／下段番号）
        for idx_b, b in enumerate(badges):
            bx = start_x + idx_b * (badge_w + badge_gap)
            by = y - badge_h / 2.0

            outer = mpatches.FancyBboxPatch(
                (bx, by), badge_w, badge_h,
                boxstyle="round,pad=0.01,rounding_size=0.15",
                facecolor="#FFF9C4" if (is_highlighted and not is_transfer) else "#FFFFFF",
                edgecolor="#DC2626" if (is_highlighted and not is_transfer) else b["color"],
                linewidth=2.8,
                zorder=6.5,
            )
            ax.add_patch(outer)

            cx = bx + badge_w / 2.0
            ax.text(
                cx, y + 0.17, b["prefix"],
                fontsize=7.2, fontweight="black", color="#0F172A",
                ha="center", va="center", zorder=7.0
            )
            ax.text(
                cx, y - 0.16, b["num"],
                fontsize=8.8, fontweight="black", color="#0F172A",
                ha="center", va="center", zorder=7.0
            )

        # 4) 駅名ラベルの最適配置（路線・バッジと重ならない位置に調整）
        half_w = total_w / 2.0 + (0.22 if is_transfer else 0.08)
        half_h = badge_h / 2.0 + (0.20 if is_transfer else 0.10)

        dx, dy, ha, va = 0.0, half_h + 0.20, "center", "bottom"
        if sta in ["一ノ瀬", "境港", "谷上町", "第1拠点", "滝沢", "終宮", "新蒼海宮", "東晴海坂", "坂柳"]:
            dx, dy, ha, va = 0.0, half_h + 0.20, "center", "bottom"
        elif sta == "晴海坂":
            dx, dy, ha, va = -half_w - 0.14, half_h + 0.10, "right", "bottom"
        elif sta == "蒼海宮":
            dx, dy, ha, va = half_w + 0.22, 0.0, "left", "center"
        elif sta in ["雪境", "氷見峰", "深淵口"]:
            dx, dy, ha, va = -half_w - 0.22, 0.0, "right", "center"
        elif sta in ["荒山村", "桜町一丁目", "白浜崎", "霧ヶ峰湖", "東都", "風見野", "北茜ヶ原", "茜ヶ原", "南部海岸", "ポータルシティ"]:
            dx, dy, ha, va = -half_w - 0.24, 0.0, "right", "center"
        elif sta == "谷上三丁目":
            dx, dy, ha, va = half_w + 0.22, 0.0, "left", "center"
        elif sta == "砂炭江":
            dx, dy, ha, va = half_w + 0.16, -half_h - 0.08, "left", "top"
        elif sta == "霧ヶ峰":
            dx, dy, ha, va = -half_w - 0.14, -half_h - 0.14, "right", "top"
        elif sta in ["桜坂", "緑山", "速見", "朝凪南"]:
            dx, dy, ha, va = -half_w - 0.22, 0.0, "right", "center"
        elif sta in ["旭ヶ丘", "朝凪"]:
            dx, dy, ha, va = 0.0, -half_h - 0.22, "center", "top"
        elif sta == "亀浜":
            dx, dy, ha, va = 0.25, half_h + 0.22, "left", "bottom"
        elif sta == "西霧ヶ峰":
            dx, dy, ha, va = -0.25, half_h + 0.20, "center", "bottom"
        elif sta == "南新都町":
            dx, dy, ha, va = -half_w - 0.14, -0.34, "right", "top"
        elif sta in ["新都町", "前哨基地"]:
            dx, dy, ha, va = half_w + 0.24, 0.0, "left", "center"
        elif sta == "七瀬":
            dx, dy, ha, va = half_w + 0.16, half_h + 0.10, "left", "bottom"

        label_text = f"★{sta}" if sta in facilities else sta
        if sta == "風見野":
            label_text += "\n(直通境界)"

        ax.text(
            x + dx, y + dy, label_text,
            fontsize=11.4 if is_transfer else 10.4,
            fontweight="bold",
            color="#0F172A",
            ha=ha, va=va, zorder=8.5,
            bbox=dict(
                boxstyle="round,pad=0.18",
                fc="#FEF08A" if is_highlighted else "white",
                ec="#F59E0B" if is_highlighted else "none",
                alpha=0.90,
            ),
        )

    ax.set_title(
        "水素鉄道 路線図 (ver5.9 - 東京メトロ風ナンバリング＆無交差レイアウト)",
        fontsize=20, fontweight="bold", pad=18, color="#0F172A"
    )
    ax.set_xlim(-3.4, 26.2)
    ax.set_ylim(-8.6, 32.2)
    ax.axis("off")

    legend_elements = [
        Line2D([0], [0], color=c, lw=5.5, label=f"{name} ({LINE_CODES.get(name, '')})")
        for name, c in colors.items()
    ]
    legend_elements.append(Line2D([0], [0], color="#2E8B57", lw=4.5, ls="-.", label="連絡線(晴海坂⇔速見)"))
    legend_elements.append(Line2D([0], [0], color="#64748B", lw=5.0, ls=":", label="徒歩連絡"))
    ax.legend(
        handles=legend_elements, loc="lower right", ncol=2, fontsize=10,
        frameon=True, facecolor="#F8FAFC", edgecolor="#CBD5E1",
        title="路線凡例（★は主要施設あり／グレー枠は乗換駅）", title_fontsize=10.5
    )

    plt.tight_layout()
    return fig


# ==========================================
# 3. 経路検索グラフ構築
# ==========================================
@st.cache_resource
def build_graph():
    G = nx.Graph()
    lines = get_lines_data()
    station_lines = {}

    for line_name, edges in lines.items():
        for u, v, w in edges:
            G.add_edge(f"{u}|{line_name}", f"{v}|{line_name}", weight_fast=w, weight_trans=1, line=line_name, is_transfer=False)
            station_lines.setdefault(u, set()).add(line_name)
            station_lines.setdefault(v, set()).add(line_name)

    for sta, slines in station_lines.items():
        sorted_slines = sorted(list(slines))
        for i in range(len(sorted_slines)):
            for j in range(i + 1, len(sorted_slines)):
                line_a = sorted_slines[i]
                line_b = sorted_slines[j]
                if sta == "風見野" and {line_a, line_b} == {"霧ヶ峰線", "南辺線"}:
                    G.add_edge(f"{sta}|{line_a}", f"{sta}|{line_b}", weight_fast=0, weight_trans=0, line="直通", is_transfer=False)
                else:
                    G.add_edge(f"{sta}|{line_a}", f"{sta}|{line_b}", weight_fast=30, weight_trans=10000, line="乗り換え", is_transfer=True)

    walks = [("谷上町", "谷上三丁目", 10), ("新都町", "南新都町", 10)]
    for u, v, w in walks:
        if u in station_lines and v in station_lines:
            for l_u in station_lines[u]:
                for l_v in station_lines[v]:
                    G.add_edge(f"{u}|{l_u}", f"{v}|{l_v}", weight_fast=w, weight_trans=10000, line="徒歩連絡", is_transfer=True)

    G.add_edge("砂炭江|桜町線(各停)", "西霧ヶ峰|南北線", weight_fast=110, weight_trans=0, line="南北線(直通)", is_transfer=False)
    G.add_edge("砂炭江|桜町線(各停)", "亀浜|東西線", weight_fast=94, weight_trans=0, line="東西線(直通)", is_transfer=False)
    G.add_edge("砂炭江|桜町線(各停)", "亀浜|新都心線", weight_fast=94, weight_trans=0, line="新都心線(直通)", is_transfer=False)

    # 晴海坂⇔速見 連絡線（東晴海坂〜晴海坂〜速見は直通可能、砂炭江⇔速見の直通は不可）
    G.add_edge("東晴海坂|晴海坂線", "晴海坂|晴海坂線(連絡)", weight_fast=25, weight_trans=1, line="晴海坂線", is_transfer=False)
    G.add_edge("晴海坂|晴海坂線(連絡)", "速見|中央都市線", weight_fast=180, weight_trans=0, line="連絡線(晴海坂⇔速見)", is_transfer=False)
    G.add_edge("晴海坂|晴海坂線", "晴海坂|晴海坂線(連絡)", weight_fast=30, weight_trans=10000, line="乗り換え", is_transfer=True)
    G.add_edge("晴海坂|中央線", "晴海坂|晴海坂線(連絡)", weight_fast=30, weight_trans=10000, line="乗り換え", is_transfer=True)

    return G, station_lines


# ==========================================
# 4. 都市工学モデルによる人口・乗降客数推計
# ==========================================
@st.cache_data
def simulate_ridership():
    G_base, station_lines = build_graph()
    coords = get_station_coords()
    facilities = get_facilities()
    all_stations = list(station_lines.keys())

    facility_weights = {
        "亀浜": 2.4, "第1拠点": 2.1, "朝凪": 2.0, "一ノ瀬": 1.8, "新蒼海宮": 1.8,
        "桜町一丁目": 1.7, "谷上町": 1.6, "荒山村": 1.6, "終宮": 1.6, "ポータルシティ": 1.5,
        "蒼海宮": 1.4, "東晴海坂": 1.4, "霧ヶ峰": 1.5, "霧ヶ峰湖": 1.35, "前哨基地": 1.35,
        "深淵口": 1.35, "茜ヶ原": 1.3, "境港": 1.3
    }

    base_mass = {}
    for s in all_stations:
        lines = station_lines[s]
        line_score = len(lines) ** 1.35
        if "中央新幹線" in lines:
            line_score += 1.6
        if "桜町線(快速)" in lines:
            line_score += 0.9
        fac_mult = facility_weights.get(s, 1.0)
        base_mass[s] = line_score * fac_mult

    urban_index = {}
    for s1 in all_stations:
        x1, y1 = coords[s1]
        surround_potential = 0.0
        for s2 in all_stations:
            if s1 == s2:
                continue
            x2, y2 = coords[s2]
            dist = math.hypot(x1 - x2, y1 - y2)
            surround_potential += base_mass[s2] / ((dist * 0.45 + 1.2) ** 1.75)
        urban_index[s1] = surround_potential

    max_u, min_u = max(urban_index.values()), min(urban_index.values())
    urban_score = {}
    for s in all_stations:
        norm = (urban_index[s] - min_u) / (max_u - min_u) if max_u > min_u else 0.5
        urban_score[s] = round(38.0 + norm * 37.0, 1)

    direct_passengers = {s: 0.0 for s in all_stations}
    transfer_passengers = {s: 0.0 for s in all_stations}

    station_power = {
        s: base_mass[s] * (0.55 + 0.95 * ((urban_score[s] - 35.0) / 40.0) ** 1.4)
        for s in all_stations
    }

    for i, s1 in enumerate(all_stations):
        for s2 in all_stations[i + 1:]:
            G_tmp = G_base.copy()
            for l in station_lines[s1]:
                G_tmp.add_edge("ORIG", f"{s1}|{l}", weight_fast=0)
            if s1 == "晴海坂":
                G_tmp.add_edge("ORIG", "晴海坂|晴海坂線(連絡)", weight_fast=0)
            for l in station_lines[s2]:
                G_tmp.add_edge(f"{s2}|{l}", "DEST", weight_fast=0)
            if s2 == "晴海坂":
                G_tmp.add_edge("晴海坂|晴海坂線(連絡)", "DEST", weight_fast=0)

            try:
                path = nx.shortest_path(G_tmp, "ORIG", "DEST", weight="weight_fast")
                travel_time = nx.shortest_path_length(G_tmp, "ORIG", "DEST", weight="weight_fast")
                od_flow = (station_power[s1] * station_power[s2]) / ((travel_time + 35.0) ** 1.15)

                direct_passengers[s1] += od_flow
                direct_passengers[s2] += od_flow

                actual_nodes = path[1:-1]
                for idx in range(len(actual_nodes) - 1):
                    u, v = actual_nodes[idx], actual_nodes[idx + 1]
                    u_sta, u_line = u.split('|')
                    v_sta, v_line = v.split('|')
                    if u_sta == v_sta and u_line != v_line:
                        edge_d = G_base.get_edge_data(u, v)
                        if edge_d and edge_d.get("is_transfer", False):
                            transfer_passengers[u_sta] += od_flow * 2.1
                        else:
                            transfer_passengers[u_sta] += od_flow * 0.4
            except nx.NetworkXNoPath:
                continue

    scale = 1800.0
    rows = []
    for s in all_stations:
        direct_val = int(direct_passengers[s] * scale)
        trans_val = int(transfer_passengers[s] * scale)
        rows.append({
            "駅名": s,
            "乗降客数(推計)": direct_val + trans_val,
            "発着需要": direct_val,
            "乗換需要": trans_val,
            "都市度スコア": urban_score[s],
            "路線数": len(station_lines[s]),
            "主要施設": facilities.get(s, "-")
        })

    df = pd.DataFrame(rows).sort_values("乗降客数(推計)", ascending=False).reset_index(drop=True)
    df.index = df.index + 1
    df.index.name = "順位"
    return df


# ==========================================
# 5. 乗換検索 & 路線別総延長ランキングヘルパー
# ==========================================
def _format_sec_jp(sec: int) -> str:
    m, s = divmod(int(sec), 60)
    return f"{m}分{s}秒" if m > 0 else f"{s}秒"


def _sum_line_range(lines_data: dict, line_name: str, start_sta: str, end_sta: str) -> tuple[int, int]:
    stas = LINES_STATIONS[line_name]
    i1, i2 = stas.index(start_sta), stas.index(end_sta)
    sub = stas[i1:i2 + 1] if i1 <= i2 else list(reversed(stas[i2:i1 + 1]))
    total = 0
    for a, b in zip(sub[:-1], sub[1:]):
        total += get_segment_time(lines_data, line_name, a, b)
    return total, len(sub) - 1


def build_line_length_rankings():
    lines_data = get_lines_data()

    solo_rows = []
    for line_name, edges in lines_data.items():
        total_sec = sum(w for _, _, w in edges)
        blocks = total_sec * BLOCKS_PER_SEC
        stas = LINES_STATIONS[line_name]
        solo_rows.append({
            "路線名": line_name,
            "区間": f"{stas[0]} 〜 {stas[-1]}",
            "推定総延長(ブロック)": blocks,
            "総延長(km換算)": round(blocks / 1000.0, 2),
            "全線所要時間": _format_sec_jp(total_sec),
            "所要秒数": total_sec,
            "駅数": len(stas),
        })
    df_solo = pd.DataFrame(solo_rows).sort_values("推定総延長(ブロック)", ascending=False).reset_index(drop=True)
    df_solo.index = df_solo.index + 1
    df_solo.index.name = "順位"

    sakura_to_sazumie_sec, sakura_to_sazumie_cnt = _sum_line_range(lines_data, "桜町線(各停)", "荒山村", "砂炭江")
    kiri_sec = sum(w for _, _, w in lines_data["霧ヶ峰線"])
    nanhen_sec = sum(w for _, _, w in lines_data["南辺線"])
    tozai_sec = sum(w for _, _, w in lines_data["東西線"])
    namboku_sec = sum(w for _, _, w in lines_data["南北線"])
    shin_kame_tsui_sec, shin_kame_tsui_cnt = _sum_line_range(lines_data, "新都心線", "亀浜", "終宮")
    shin_kame_toto_sec, shin_kame_toto_cnt = _sum_line_range(lines_data, "新都心線", "亀浜", "東都")
    harumi_east_sec, _ = _sum_line_range(lines_data, "晴海坂線", "東晴海坂", "晴海坂")
    chuo_toshi_sec = sum(w for _, _, w in lines_data["中央都市線"])

    through_defs = [
        (
            "霧ヶ峰線 ⇔ 南辺線（直通）",
            "深淵口 〜 風見野 〜 前哨基地",
            kiri_sec + nanhen_sec,
            len(LINES_STATIONS["霧ヶ峰線"]) + len(LINES_STATIONS["南辺線"]) - 1,
            "直通系統",
        ),
        (
            "桜町線(各停) ⇔ 東西線（直通）",
            "荒山村 〜 砂炭江 ⇔ 亀浜 〜 一ノ瀬",
            sakura_to_sazumie_sec + 94 + tozai_sec,
            (sakura_to_sazumie_cnt + 1) + len(LINES_STATIONS["東西線"]),
            "直通系統",
        ),
        (
            "桜町線(各停) ⇔ 新都心線・終宮方面（直通）",
            "荒山村 〜 砂炭江 ⇔ 亀浜 〜 終宮",
            sakura_to_sazumie_sec + 94 + shin_kame_tsui_sec,
            (sakura_to_sazumie_cnt + 1) + (shin_kame_tsui_cnt + 1),
            "直通系統",
        ),
        (
            "桜町線(各停) ⇔ 新都心線・東都方面（直通）",
            "荒山村 〜 砂炭江 ⇔ 亀浜 〜 東都",
            sakura_to_sazumie_sec + 94 + shin_kame_toto_sec,
            (sakura_to_sazumie_cnt + 1) + (shin_kame_toto_cnt + 1),
            "直通系統",
        ),
        (
            "桜町線(各停) ⇔ 南北線（直通）",
            "荒山村 〜 砂炭江 ⇔ 西霧ヶ峰 〜 前哨基地",
            sakura_to_sazumie_sec + 110 + namboku_sec,
            (sakura_to_sazumie_cnt + 1) + len(LINES_STATIONS["南北線"]),
            "直通系統",
        ),
        (
            "晴海坂線 ⇔ 中央都市線（連絡直通）",
            "東晴海坂 〜 晴海坂 ⇔ 速見 〜 朝凪",
            harumi_east_sec + 180 + chuo_toshi_sec,
            2 + len(LINES_STATIONS["中央都市線"]),
            "直通系統",
        ),
    ]

    through_rows = []
    for name, span, sec, sta_cnt, kind in through_defs:
        blocks = sec * BLOCKS_PER_SEC
        through_rows.append({
            "路線・運転系統": name,
            "種別": kind,
            "区間": span,
            "推定総延長(ブロック)": blocks,
            "総延長(km換算)": round(blocks / 1000.0, 2),
            "全線所要時間": _format_sec_jp(sec),
            "所要秒数": sec,
            "駅数": sta_cnt,
        })

    for solo_line in ["桜町線(快速)", "桜町線(各停)", "中央線", "東都線", "中央新幹線"]:
        sec = sum(w for _, _, w in lines_data[solo_line])
        blocks = sec * BLOCKS_PER_SEC
        stas = LINES_STATIONS[solo_line]
        through_rows.append({
            "路線・運転系統": solo_line,
            "種別": "単独路線",
            "区間": f"{stas[0]} 〜 {stas[-1]}",
            "推定総延長(ブロック)": blocks,
            "総延長(km換算)": round(blocks / 1000.0, 2),
            "全線所要時間": _format_sec_jp(sec),
            "所要秒数": sec,
            "駅数": len(stas),
        })

    df_through = pd.DataFrame(through_rows).sort_values("推定総延長(ブロック)", ascending=False).reset_index(drop=True)
    df_through.index = df_through.index + 1
    df_through.index.name = "順位"

    return df_through, df_solo


def search_route(start_sta: str, end_sta: str, priority: str = "fast"):
    G_base, station_lines = build_graph()
    G_tmp = G_base.copy()
    for l in station_lines[start_sta]:
        G_tmp.add_edge("ORIG", f"{start_sta}|{l}", weight_fast=0, weight_trans=0)
    if start_sta == "晴海坂":
        G_tmp.add_edge("ORIG", "晴海坂|晴海坂線(連絡)", weight_fast=0, weight_trans=0)
    for l in station_lines[end_sta]:
        G_tmp.add_edge(f"{end_sta}|{l}", "DEST", weight_fast=0, weight_trans=0)
    if end_sta == "晴海坂":
        G_tmp.add_edge("晴海坂|晴海坂線(連絡)", "DEST", weight_fast=0, weight_trans=0)

    weight_key = "weight_fast" if priority == "fast" else "weight_trans"
    path = nx.shortest_path(G_tmp, "ORIG", "DEST", weight=weight_key)
    actual_nodes = path[1:-1]

    steps = []
    total_time = 0
    transfer_count = 0
    visited_stations = [actual_nodes[0].split('|')[0]]

    for i in range(len(actual_nodes) - 1):
        u, v = actual_nodes[i], actual_nodes[i + 1]
        u_sta, u_line = u.split('|')
        v_sta, v_line = v.split('|')
        edge = G_base.get_edge_data(u, v)
        sec = int(edge.get("weight_fast", 0))
        edge_line = edge.get("line", u_line)
        is_transfer = edge.get("is_transfer", False)

        total_time += sec
        if is_transfer:
            transfer_count += 1
            steps.append({
                "type": "transfer",
                "label": edge_line,
                "from": u_sta,
                "to": v_sta,
                "sec": sec,
            })
        elif edge_line == "直通":
            steps.append({
                "type": "through",
                "label": f"{u_line} → {v_line} 直通運転",
                "from": u_sta,
                "to": v_sta,
                "sec": sec,
            })
        else:
            if steps and steps[-1]["type"] == "ride" and steps[-1]["line"] == edge_line:
                steps[-1]["stations"].append(v_sta)
                steps[-1]["to"] = v_sta
                steps[-1]["sec"] += sec
            else:
                steps.append({
                    "type": "ride",
                    "line": edge_line,
                    "from": u_sta,
                    "to": v_sta,
                    "stations": [u_sta, v_sta],
                    "sec": sec,
                })
        if v_sta not in visited_stations:
            visited_stations.append(v_sta)

    return steps, total_time, transfer_count, visited_stations


# ==========================================
# 6. 車内LCD・自動放送モジュール（前半ヘルパー）
# ==========================================
LINE_EN_DISPLAY = {
    "中央線": "Chuo Line",
    "桜町線(各停)": "Sakuramachi Line Local",
    "桜町線(快速)": "Sakuramachi Line Rapid",
    "東西線": "Tozai Line",
    "南北線": "Namboku Line",
    "霧ヶ峰線": "Kirigamine Line",
    "南辺線": "Nanhen Line",
    "新都心線": "Shintoshin Line",
    "中央都市線": "Chuo-Toshi Line",
    "東都線": "Toto Line",
    "中央新幹線": "Chuo Shinkansen",
    "晴海坂線": "Harumizaka Line",
}

LINE_EN_SPEECH = {
    "中央線": "Choo-oh Line",
    "桜町線(各停)": "Sakura machi Line Local",
    "桜町線(快速)": "Sakura machi Line Rapid",
    "東西線": "Toh-zai Line",
    "南北線": "Namboku Line",
    "霧ヶ峰線": "Kirigami neh Line",
    "南辺線": "Nan-hen Line",
    "新都心線": "Shin toshin Line",
    "中央都市線": "Choo-oh Toshi Line",
    "東都線": "Toh-toh Line",
    "中央新幹線": "Choo-oh Shinkansen",
    "晴海坂線": "Harumi zaka Line",
}

LINE_SPEECH_JP = {
    "中央線": "ちゅうおうせん",
    "桜町線(各停)": "さくらまちせん、かくえきていしゃ",
    "桜町線(快速)": "さくらまちせん、かいそく",
    "東西線": "とうざいせん",
    "南北線": "なんぼくせん",
    "霧ヶ峰線": "きりがみねせん",
    "南辺線": "ナンヘンセン",
    "新都心線": "しんとしんせん",
    "中央都市線": "ちゅうおうとしせん",
    "東都線": "とうとせん",
    "中央新幹線": "ちゅうおうしんかんせん",
    "晴海坂線": "ハルミザカセン",
}

LINE_DISP_JP = {
    "桜町線(各停)": "桜町線各駅停車",
    "桜町線(快速)": "桜町線快速",
}

STATION_SPEECH_JP = {
    "白浜崎": "シラハマザキ",
    "亀浜": "カメハマ",
    "晴海坂": "ハルミザカ",
    "東晴海坂": "ヒガシハルミザカ",
    "茜ヶ原": "アカネガハラ",
    "北茜ヶ原": "キタアカネガハラ",
    "雪境": "ユキザカイ",
    "氷見峰": "ヒミネ",
    "深淵口": "シンエングチ",
    "ポータルシティ": "ポータルシティ",
}

STATION_EN_DISPLAY = {
    "一ノ瀬": "Ichinose",
    "境港": "Sakaiminato",
    "谷上町": "Tanikami-cho",
    "第1拠点": "Dai-ichi Kyoten",
    "晴海坂": "Harumizaka",
    "滝沢": "Takisawa",
    "終宮": "Tsuinomiya",
    "新蒼海宮": "Shin-Sokaigu",
    "蒼海宮": "Sokaigu",
    "雪境": "Yukizakai",
    "氷見峰": "Himine",
    "深淵口": "Shin-enguchi",
    "荒山村": "Arayamamura",
    "桜町一丁目": "Sakuramachi-itchome",
    "谷上三丁目": "Tanikami-sanchome",
    "白浜崎": "Shirahamazaki",
    "砂炭江": "Sazumie",
    "霧ヶ峰": "Kirigamine",
    "霧ヶ峰湖": "Kirigamineko",
    "東都": "Toto",
    "風見野": "Kazamino",
    "北茜ヶ原": "Kita-Akanegahara",
    "茜ヶ原": "Akanegahara",
    "桜坂": "Sakurazaka",
    "緑山": "Midoriyama",
    "旭ヶ丘": "Asahigaoka",
    "亀浜": "Kamehama",
    "西霧ヶ峰": "Nishi-Kirigamine",
    "新都町": "Shin-Miyakomachi",
    "七瀬": "Nanase",
    "前哨基地": "Zenshokichi",
    "朝凪": "Asanagi",
    "速見": "Hayami",
    "南新都町": "Minami-Shin-Miyakomachi",
    "朝凪南": "Asanagi-Minami",
    "東晴海坂": "Higashi-Harumizaka",
    "南部海岸": "Nambu-Kaigan",
    "ポータルシティ": "Portal City",
    "坂柳": "Sakayanagi",
}

STATION_EN_SPEECH = {
    "一ノ瀬": "Ichino seh",
    "境港": "Sakai Minato",
    "谷上町": "Tanikami choh",
    "第1拠点": "Dai ichi Kyoh ten",
    "晴海坂": "Harumi zaka",
    "滝沢": "Taki sawa",
    "終宮": "Tsu-ee no miya",
    "新蒼海宮": "Shin Sohkai goo",
    "蒼海宮": "Sohkai goo",
    "雪境": "Yuki zakai",
    "氷見峰": "Himi neh",
    "深淵口": "Shin en goochi",
    "荒山村": "Arayama mura",
    "桜町一丁目": "Sakura machi it-choh-meh",
    "谷上三丁目": "Tanikami san-choh-meh",
    "白浜崎": "Shirahama zaki",
    "砂炭江": "Sazumi eh",
    "霧ヶ峰": "Kirigami neh",
    "霧ヶ峰湖": "Kirigami neko",
    "東都": "Toh-toh",
    "風見野": "Kazami noh",
    "北茜ヶ原": "Kita Akaneh gahara",
    "茜ヶ原": "Akaneh gahara",
    "桜坂": "Sakura zaka",
    "緑山": "Midori yama",
    "旭ヶ丘": "Asahi gaoka",
    "亀浜": "Kameh hama",
    "西霧ヶ峰": "Nishi Kirigami neh",
    "新都町": "Shin Miyako machi",
    "七瀬": "Nana seh",
    "前哨基地": "Zenshoh kichi",
    "朝凪": "Asa nagi",
    "速見": "Hayami",
    "南新都町": "Minami Shin Miyako machi",
    "朝凪南": "Asa nagi Minami",
    "東晴海坂": "Higashi Harumi zaka",
    "南部海岸": "Nambu Kaigan",
    "ポータルシティ": "Portal City",
    "坂柳": "Saka yanagi",
}

WALK_TRANSFERS = {
    "谷上町": "谷上三丁目",
    "谷上三丁目": "谷上町",
    "新都町": "南新都町",
    "南新都町": "新都町",
}


def get_station_jp_speech(sta: str, kana_map: dict) -> str:
    if sta in STATION_SPEECH_JP:
        return STATION_SPEECH_JP[sta]
    return kana_map.get(sta, sta)


def get_line_jp_disp(line_name: str) -> str:
    return LINE_DISP_JP.get(line_name, line_name)


def get_station_en_display(sta: str) -> str:
    return STATION_EN_DISPLAY.get(sta, sta)


def get_station_en_speech(sta: str) -> str:
    return STATION_EN_SPEECH.get(sta, STATION_EN_DISPLAY.get(sta, sta))


def get_segment_time(lines_data: dict, line_name: str, u: str, v: str) -> int:
    for a, b, w in lines_data.get(line_name, []):
        if (a == u and b == v) or (a == v and b == u):
            return int(w)
    return 40


def _build_line_segments(lines_data: dict, line_name: str, stations: list):
    segs = []
    for i in range(len(stations) - 1):
        u, v = stations[i], stations[i + 1]
        segs.append((u, v, get_segment_time(lines_data, line_name, u, v), line_name))
    return segs


def get_route_branch_options(selected_line: str, is_forward: bool, depart_sta: str, lines_data: dict):
    base_stations = LINES_STATIONS[selected_line]
    ordered = base_stations if is_forward else list(reversed(base_stations))
    start_idx = ordered.index(depart_sta)
    default_tail = ordered[start_idx:]

    if selected_line == "霧ヶ峰線" and is_forward:
        segs = _build_line_segments(lines_data, "霧ヶ峰線", default_tail)
        segs.append(("風見野", "前哨基地", get_segment_time(lines_data, "南辺線", "風見野", "前哨基地"), "南辺線"))
        return (
            None,
            "🔄 自動直通：風見野から「南辺線（前哨基地行き）」へ自動的にLCD・放送が切り替わります。",
            [{
                "id": "auto_nanhen",
                "label": "南辺線直通 前哨基地行き",
                "dest": "前哨基地",
                "through_line": "南辺線",
                "raw_segments": segs,
            }],
        )

    if selected_line == "南辺線" and not is_forward:
        segs = _build_line_segments(lines_data, "南辺線", default_tail)
        kiri_up = list(reversed(LINES_STATIONS["霧ヶ峰線"]))
        segs.extend(_build_line_segments(lines_data, "霧ヶ峰線", kiri_up))
        return (
            None,
            "🔄 自動直通：風見野から「霧ヶ峰線（深淵口行き）」へ自動的にLCD・放送が切り替わります。",
            [{
                "id": "auto_kirigamine",
                "label": "霧ヶ峰線直通 深淵口行き",
                "dest": "深淵口",
                "through_line": "霧ヶ峰線",
                "raw_segments": segs,
            }],
        )

    if selected_line == "桜町線(各停)" and is_forward and "砂炭江" in default_tail:
        j_idx = default_tail.index("砂炭江")
        prefix_segs = _build_line_segments(lines_data, "桜町線(各停)", default_tail[:j_idx + 1])

        opt_sakura = _build_line_segments(lines_data, "桜町線(各停)", default_tail)
        namboku_tail = LINES_STATIONS["南北線"]
        opt_namboku = list(prefix_segs) + [("砂炭江", "西霧ヶ峰", 110, "南北線")] + _build_line_segments(lines_data, "南北線", namboku_tail)

        shin_to_toto = ["亀浜", "新都町", "朝凪", "東都"]
        opt_shin_toto = list(prefix_segs) + [("砂炭江", "亀浜", 94, "新都心線")] + _build_line_segments(lines_data, "新都心線", shin_to_toto)

        opt_shin_tsui = list(prefix_segs) + [("砂炭江", "亀浜", 94, "新都心線"), ("亀浜", "終宮", get_segment_time(lines_data, "新都心線", "亀浜", "終宮"), "新都心線")]

        tozai_to_ichinose = list(reversed(LINES_STATIONS["東西線"]))
        opt_tozai = list(prefix_segs) + [("砂炭江", "亀浜", 94, "東西線")] + _build_line_segments(lines_data, "東西線", tozai_to_ichinose)

        return (
            "砂炭江",
            "",
            [
                {"id": "sakura_main", "label": "桜町線(各停) 茜ヶ原行き", "dest": "茜ヶ原", "through_line": "", "raw_segments": opt_sakura},
                {"id": "to_namboku", "label": "南北線直通 前哨基地行き", "dest": "前哨基地", "through_line": "南北線", "raw_segments": opt_namboku},
                {"id": "to_shin_toto", "label": "新都心線直通 東都行き", "dest": "東都", "through_line": "新都心線", "raw_segments": opt_shin_toto},
                {"id": "to_shin_tsui", "label": "新都心線直通 終宮行き", "dest": "終宮", "through_line": "新都心線", "raw_segments": opt_shin_tsui},
                {"id": "to_tozai", "label": "東西線直通 一ノ瀬行き", "dest": "一ノ瀬", "through_line": "東西線", "raw_segments": opt_tozai},
            ],
        )

    if selected_line == "南北線" and not is_forward and "西霧ヶ峰" in default_tail:
        base_segs = _build_line_segments(lines_data, "南北線", default_tail)
        sakura_up = ["砂炭江", "白浜崎", "谷上三丁目", "桜町一丁目", "荒山村"]
        opt_sakura_up = list(base_segs) + [("西霧ヶ峰", "砂炭江", 110, "桜町線(各停)")] + _build_line_segments(lines_data, "桜町線(各停)", sakura_up)
        return (
            "西霧ヶ峰",
            "",
            [
                {"id": "namboku_end", "label": "南北線 西霧ヶ峰止まり", "dest": "西霧ヶ峰", "through_line": "", "raw_segments": base_segs},
                {"id": "namboku_to_sakura", "label": "桜町線(各停)直通 荒山村行き", "dest": "荒山村", "through_line": "桜町線(各停)", "raw_segments": opt_sakura_up},
            ],
        )

    if selected_line == "東西線" and is_forward and "亀浜" in default_tail:
        base_segs = _build_line_segments(lines_data, "東西線", default_tail)
        sakura_up = ["砂炭江", "白浜崎", "谷上三丁目", "桜町一丁目", "荒山村"]
        opt_sakura_up = list(base_segs) + [("亀浜", "砂炭江", 94, "桜町線(各停)")] + _build_line_segments(lines_data, "桜町線(各停)", sakura_up)
        return (
            "亀浜",
            "",
            [
                {"id": "tozai_end", "label": "東西線 亀浜止まり", "dest": "亀浜", "through_line": "", "raw_segments": base_segs},
                {"id": "tozai_to_sakura", "label": "桜町線(各停)直通 荒山村行き", "dest": "荒山村", "through_line": "桜町線(各停)", "raw_segments": opt_sakura_up},
            ],
        )

    if selected_line == "新都心線" and "亀浜" in default_tail:
        j_idx = default_tail.index("亀浜")
        prefix_segs = _build_line_segments(lines_data, "新都心線", default_tail[:j_idx + 1])
        base_segs = _build_line_segments(lines_data, "新都心線", default_tail)
        sakura_up = ["砂炭江", "白浜崎", "谷上三丁目", "桜町一丁目", "荒山村"]
        opt_sakura_up = list(prefix_segs) + [("亀浜", "砂炭江", 94, "桜町線(各停)")] + _build_line_segments(lines_data, "桜町線(各停)", sakura_up)
        end_sta = default_tail[-1]
        return (
            "亀浜",
            "",
            [
                {"id": "shin_main", "label": f"新都心線 {end_sta}行き", "dest": end_sta, "through_line": "", "raw_segments": base_segs},
                {"id": "shin_to_sakura", "label": "桜町線(各停)直通 荒山村行き", "dest": "荒山村", "through_line": "桜町線(各停)", "raw_segments": opt_sakura_up},
            ],
        )

    if selected_line == "晴海坂線" and not is_forward and "晴海坂" in default_tail:
        j_idx = default_tail.index("晴海坂")
        prefix_segs = _build_line_segments(lines_data, "晴海坂線", default_tail[:j_idx + 1])
        opt_harumi = _build_line_segments(lines_data, "晴海坂線", default_tail)
        opt_chuo_toshi = (
            list(prefix_segs)
            + [("晴海坂", "速見", 180, "中央都市線")]
            + _build_line_segments(lines_data, "中央都市線", LINES_STATIONS["中央都市線"])
        )
        return (
            "晴海坂（砂炭江方面分岐）",
            "",
            [
                {"id": "harumi_sazumie", "label": "晴海坂線 砂炭江行き", "dest": "砂炭江", "through_line": "", "raw_segments": opt_harumi},
                {"id": "harumi_to_chuotoshi", "label": "中央都市線直通 朝凪行き（速見経由）", "dest": "朝凪", "through_line": "中央都市線", "raw_segments": opt_chuo_toshi},
            ],
        )

    if selected_line == "中央都市線" and not is_forward and "速見" in default_tail:
        base_segs = _build_line_segments(lines_data, "中央都市線", default_tail)
        opt_harumi_east = (
            list(base_segs)
            + [("速見", "晴海坂", 180, "晴海坂線")]
            + [("晴海坂", "東晴海坂", get_segment_time(lines_data, "晴海坂線", "晴海坂", "東晴海坂"), "晴海坂線")]
        )
        return (
            "速見",
            "",
            [
                {"id": "chuotoshi_end", "label": "中央都市線 速見止まり", "dest": "速見", "through_line": "", "raw_segments": base_segs},
                {"id": "chuotoshi_to_harumi", "label": "晴海坂線直通 東晴海坂行き（連絡線経由）", "dest": "東晴海坂", "through_line": "晴海坂線", "raw_segments": opt_harumi_east},
            ],
        )

    base_segs = _build_line_segments(lines_data, selected_line, default_tail)
    return (
        None,
        "",
        [{
            "id": "normal",
            "label": f"{selected_line} {default_tail[-1]}行き",
            "dest": default_tail[-1],
            "through_line": "",
            "raw_segments": base_segs,
        }],
    )


def get_transfers_for_station(
    sta: str,
    current_line: str,
    lines_stations: dict,
    line_colors: dict,
    exclude_lines=None,
):
    excluded = {current_line}
    if exclude_lines:
        excluded.update(exclude_lines)

    transfers = []
    seen = set()
    for l_name, stas in lines_stations.items():
        if l_name not in excluded and sta in stas and l_name not in seen:
            seen.add(l_name)
            num_info = get_station_number(l_name, sta)
            transfers.append({
                "name": l_name,
                "disp_jp": get_line_jp_disp(l_name),
                "en": LINE_EN_DISPLAY.get(l_name, l_name),
                "en_speech": LINE_EN_SPEECH.get(l_name, l_name),
                "speech_jp": LINE_SPEECH_JP.get(l_name, l_name),
                "color": line_colors.get(l_name, "#64748B"),
                "numPrefix": num_info["prefix"],
                "numVal": num_info["num"],
                "walk_note": "",
            })
    if sta in WALK_TRANSFERS:
        partner = WALK_TRANSFERS[sta]
        for l_name, stas in lines_stations.items():
            if l_name not in excluded and partner in stas and l_name not in seen:
                seen.add(l_name)
                num_info = get_station_number(l_name, partner)
                transfers.append({
                    "name": l_name,
                    "disp_jp": get_line_jp_disp(l_name),
                    "en": LINE_EN_DISPLAY.get(l_name, l_name),
                    "en_speech": LINE_EN_SPEECH.get(l_name, l_name),
                    "speech_jp": LINE_SPEECH_JP.get(l_name, l_name),
                    "color": line_colors.get(l_name, "#64748B"),
                    "numPrefix": num_info["prefix"],
                    "numVal": num_info["num"],
                    "walk_note": f"徒歩連絡:{partner}",
                })
    return transfers


def _join_en_list(items: list, conj: str = "and") -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} {conj} {items[1]}"
    return ", ".join(items[:-1]) + f", {conj} {items[-1]}"


def build_rapid_announcements(remaining_stops: list, kana_map: dict):
    result = {
        "soon_jp": "",
        "soon_jp_disp": "",
        "soon_en_speech": "",
        "soon_en_disp": "",
        "greet_stops_jp": "",
        "greet_stops_jp_disp": "",
        "greet_stops_en_speech": "",
        "greet_stops_en_disp": "",
    }
    if len(remaining_stops) < 2:
        return result

    v = remaining_stops[0]
    after_v = remaining_stops[1]
    term = remaining_stops[-1]

    if v not in SAKURAMACHI_ALL_STATIONS or after_v not in SAKURAMACHI_ALL_STATIONS:
        return result

    is_down = SAKURAMACHI_ALL_STATIONS.index(after_v) > SAKURAMACHI_ALL_STATIONS.index(v)
    full_order = SAKURAMACHI_ALL_STATIONS if is_down else list(reversed(SAKURAMACHI_ALL_STATIONS))

    idx_v = full_order.index(v)
    idx_after = full_order.index(after_v)
    skipped = full_order[idx_v + 1:idx_after]

    all_stops_from_v = (
        len(remaining_stops) >= 3
        and full_order[idx_v:idx_v + len(remaining_stops)] == remaining_stops
    )

    all_stops_until_sta = ""
    if not skipped and not all_stops_from_v:
        for k in range(len(remaining_stops) - 1):
            a_idx = full_order.index(remaining_stops[k])
            b_idx = full_order.index(remaining_stops[k + 1])
            if b_idx - a_idx > 1:
                all_stops_until_sta = remaining_stops[k]
                break

    v_jp_sp = get_station_jp_speech(v, kana_map)
    v_en_sp = get_station_en_speech(v)
    v_en_dp = get_station_en_display(v)

    after_jp_sp = get_station_jp_speech(after_v, kana_map)
    after_en_sp = get_station_en_speech(after_v)
    after_en_dp = get_station_en_display(after_v)

    term_jp_sp = get_station_jp_speech(term, kana_map)
    term_en_sp = get_station_en_speech(term)
    term_en_dp = get_station_en_display(term)

    is_after_terminal = (after_v == term)
    next_jp_sp = f"終点、{after_jp_sp}" if is_after_terminal else after_jp_sp
    next_jp_dp = f"終点、{after_v}" if is_after_terminal else after_v
    next_en_sp = f"{after_en_sp}, the last stop" if is_after_terminal else after_en_sp
    next_en_dp = f"{after_en_dp}, the last stop" if is_after_terminal else after_en_dp

    soon_jp_parts = [f"{v_jp_sp}えきのつぎは、{next_jp_sp}にとまります。"]
    soon_jp_disp_parts = [f"{v}駅の次は、{next_jp_dp}に止まります。"]
    soon_en_sp_parts = [f"After {v_en_sp}, the next stop will be {next_en_sp}."]
    soon_en_dp_parts = [f"After {v_en_dp}, the next stop will be {next_en_dp}."]

    if skipped:
        sk_jp_sp = "、".join([f"{get_station_jp_speech(s, kana_map)}えき" for s in skipped])
        sk_jp_dp = "、".join([f"{s}駅" for s in skipped])
        sk_en_sp = _join_en_list([get_station_en_speech(s) for s in skipped], conj="or")
        sk_en_dp = _join_en_list([get_station_en_display(s) for s in skipped], conj="or")

        soon_jp_parts.append(f"{sk_jp_sp}にはとまりません。")
        soon_jp_disp_parts.append(f"{sk_jp_dp}には止まりません。")
        soon_en_sp_parts.append(f"This train does not stop at {sk_en_sp}.")
        soon_en_dp_parts.append(f"This train does not stop at {sk_en_dp}.")
    elif all_stops_from_v:
        soon_jp_parts.append(f"{v_jp_sp}えきよりさきは、しゅうてん、{term_jp_sp}まで、かくえきにとまります。")
        soon_jp_disp_parts.append(f"{v}駅より先は、終点{term}まで各駅に止まります。")
        soon_en_sp_parts.append(f"From {v_en_sp} onward, this train makes all stops to {term_en_sp}.")
        soon_en_dp_parts.append(f"From {v_en_dp} onward, this train makes all stops to {term_en_dp}.")
    elif all_stops_until_sta:
        b_jp_sp = get_station_jp_speech(all_stops_until_sta, kana_map)
        b_en_sp = get_station_en_speech(all_stops_until_sta)
        b_en_dp = get_station_en_display(all_stops_until_sta)
        soon_jp_parts.append(f"{b_jp_sp}えきまでは、かくえきにとまります。")
        soon_jp_disp_parts.append(f"{all_stops_until_sta}駅までは各駅に止まります。")
        soon_en_sp_parts.append(f"This train makes all stops until {b_en_sp}.")
        soon_en_dp_parts.append(f"This train makes all stops until {b_en_dp}.")

    result["soon_jp"] = " " + "".join(soon_jp_parts)
    result["soon_jp_disp"] = " " + "".join(soon_jp_disp_parts)
    result["soon_en_speech"] = " " + " ".join(soon_en_sp_parts)
    result["soon_en_disp"] = " " + " ".join(soon_en_dp_parts)

    tail_all_start = None
    for k in range(len(remaining_stops) - 2):
        sub_rem = remaining_stops[k:]
        s_idx = full_order.index(sub_rem[0])
        if full_order[s_idx:s_idx + len(sub_rem)] == sub_rem:
            tail_all_start = k
            break

    head_all_end = None
    if tail_all_start is None and all_stops_until_sta:
        head_all_end = remaining_stops.index(all_stops_until_sta)

    if tail_all_start is not None and tail_all_start > 0:
        b_sta = remaining_stops[tail_all_start]
        rapid_part = remaining_stops[:tail_all_start + 1]
        rp_jp_sp = "、".join([get_station_jp_speech(s, kana_map) for s in rapid_part])
        rp_jp_dp = "、".join(rapid_part)
        rp_en_sp = _join_en_list([get_station_en_speech(s) for s in rapid_part], conj="and")
        rp_en_dp = _join_en_list([get_station_en_display(s) for s in rapid_part], conj="and")
        b_jp_sp = get_station_jp_speech(b_sta, kana_map)
        b_en_sp = get_station_en_speech(b_sta)
        b_en_dp = get_station_en_display(b_sta)

        result["greet_stops_jp"] = (
            f"停車駅は、{rp_jp_sp}です。{b_jp_sp}えきよりさきは、しゅうてん、{term_jp_sp}まで、かくえきにとまります。"
        )
        result["greet_stops_jp_disp"] = (
            f"停車駅は{rp_jp_dp}です。{b_sta}駅より先は、終点{term}まで各駅に止まります。"
        )
        result["greet_stops_en_speech"] = (
            f"This train stops at {rp_en_sp}. From {b_en_sp} onward, this train makes all stops to {term_en_sp}."
        )
        result["greet_stops_en_disp"] = (
            f"This train stops at {rp_en_dp}. From {b_en_dp} onward, this train makes all stops to {term_en_dp}."
        )
    elif tail_all_start == 0:
        result["greet_stops_jp"] = f"この先、しゅうてん、{term_jp_sp}まで、かくえきにとまります。"
        result["greet_stops_jp_disp"] = f"この先、終点{term}まで各駅に止まります。"
        result["greet_stops_en_speech"] = f"This train makes all stops to {term_en_sp}."
        result["greet_stops_en_disp"] = f"This train makes all stops to {term_en_dp}."
    elif head_all_end is not None and head_all_end + 1 < len(remaining_stops):
        b_sta = remaining_stops[head_all_end]
        after_part = remaining_stops[head_all_end + 1:]
        b_jp_sp = get_station_jp_speech(b_sta, kana_map)
        b_en_sp = get_station_en_speech(b_sta)
        b_en_dp = get_station_en_display(b_sta)

        if len(after_part) >= 2:
            ap_mid_jp_sp = "、".join([get_station_jp_speech(s, kana_map) for s in after_part[:-1]])
            ap_last_jp_sp = get_station_jp_speech(after_part[-1], kana_map)
            ap_mid_jp_dp = "、".join(after_part[:-1])
            ap_en_sp = _join_en_list([get_station_en_speech(s) for s in after_part], conj="and")
            ap_en_dp = _join_en_list([get_station_en_display(s) for s in after_part], conj="and")

            result["greet_stops_jp"] = (
                f"{b_jp_sp}えきまでは、かくえきにとまります。そのさきの停車駅は、{ap_mid_jp_sp}、終点、{ap_last_jp_sp}です。"
            )
            result["greet_stops_jp_disp"] = (
                f"{b_sta}駅までは各駅に止まります。その先の停車駅は{ap_mid_jp_dp}、終点{after_part[-1]}です。"
            )
            result["greet_stops_en_speech"] = (
                f"This train makes all stops until {b_en_sp}. After {b_en_sp}, this train stops at {ap_en_sp}."
            )
            result["greet_stops_en_disp"] = (
                f"This train makes all stops until {b_en_dp}. After {b_en_dp}, this train stops at {ap_en_dp}."
            )

    return result


def build_announcement_scripts(
    line_name: str,
    through_line: str,
    next_sta: str,
    next_sta_num: dict,
    terminal_sta: str,
    remaining_stops: list,
    kana_map: dict,
    transfers: list,
    is_major: bool,
    is_terminal: bool,
    include_greet: bool,
    include_manner: bool,
):
    sta_jp_speech = get_station_jp_speech(next_sta, kana_map)
    sta_en_disp = get_station_en_display(next_sta)
    sta_en_speech = get_station_en_speech(next_sta)

    num_code = next_sta_num["code"]
    num_speech = next_sta_num["speech"]

    term_jp_speech = get_station_jp_speech(terminal_sta, kana_map)
    term_en_disp = get_station_en_display(terminal_sta)
    term_en_speech = get_station_en_speech(terminal_sta)

    line_jp_speech = LINE_SPEECH_JP.get(line_name, line_name)
    line_jp_disp = get_line_jp_disp(line_name)
    line_en_disp = LINE_EN_DISPLAY.get(line_name, line_name)
    line_en_speech = LINE_EN_SPEECH.get(line_name, line_name)

    rapid_info = (
        build_rapid_announcements(remaining_stops, kana_map)
        if line_name == "桜町線(快速)"
        else {
            "soon_jp": "", "soon_jp_disp": "", "soon_en_speech": "", "soon_en_disp": "",
            "greet_stops_jp": "", "greet_stops_jp_disp": "", "greet_stops_en_speech": "", "greet_stops_en_disp": "",
        }
    )

    tr_jp_speech = ""
    tr_jp_disp = ""
    tr_en_speech = ""
    tr_en_disp = ""
    if transfers:
        tr_jp_speech = f" {'、'.join([t['speech_jp'] for t in transfers])}はお乗り換えです。"
        tr_jp_disp = f" {'、'.join([t['disp_jp'] for t in transfers])}はお乗り換えです。"

        t_en_sp = [f"the {t['en_speech']}" for t in transfers]
        t_en_dp = [f"the {t['en']}" for t in transfers]
        tr_en_speech = " Please change here for " + _join_en_list(t_en_sp, conj="and") + "."
        tr_en_disp = " Please change here for " + _join_en_list(t_en_dp, conj="and") + "."

    greet_basic_jp = ""
    greet_basic_jp_disp = ""
    greet_basic_en_speech = ""
    greet_basic_en_disp = ""
    greet_stops_jp = ""
    greet_stops_jp_disp = ""
    greet_stops_en_speech = ""
    greet_stops_en_disp = ""

    if include_greet:
        if through_line:
            th_jp_speech = LINE_SPEECH_JP.get(through_line, through_line)
            th_jp_disp = get_line_jp_disp(through_line)
            th_en_disp = LINE_EN_DISPLAY.get(through_line, through_line)
            th_en_speech = LINE_EN_SPEECH.get(through_line, through_line)

            greet_basic_jp = (
                f"本日も、{line_jp_speech}をご利用いただきまして、ありがとうございます。"
                f"この電車は、{th_jp_speech}直通、{line_jp_speech}、{term_jp_speech}行きです。"
            )
            greet_basic_jp_disp = (
                f"本日も{line_jp_disp}をご利用いただきましてありがとうございます。"
                f"この電車は{th_jp_disp}直通、{line_jp_disp}、{terminal_sta}行きです。"
            )
            greet_basic_en_speech = (
                f"Thank you for riding the {line_en_speech}. "
                f"This is the {line_en_speech} bound for {term_en_speech}, "
                f"with through service to the {th_en_speech}."
            )
            greet_basic_en_disp = (
                f"Thank you for riding the {line_en_disp}. "
                f"This is the {line_en_disp} bound for {term_en_disp}, "
                f"with through service to the {th_en_disp}."
            )
        else:
            greet_basic_jp = (
                f"本日も、{line_jp_speech}をご利用いただきまして、ありがとうございます。"
                f"この電車は、{term_jp_speech}行きです。"
            )
            greet_basic_jp_disp = (
                f"本日も{line_jp_disp}をご利用いただきましてありがとうございます。"
                f"この電車は{terminal_sta}行きです。"
            )
            greet_basic_en_speech = (
                f"Thank you for riding the {line_en_speech}. "
                f"This train is bound for {term_en_speech}."
            )
            greet_basic_en_disp = (
                f"Thank you for riding the {line_en_disp}. "
                f"This train is bound for {term_en_disp}."
            )

        if rapid_info["greet_stops_jp"]:
            greet_stops_jp = rapid_info["greet_stops_jp"]
            greet_stops_jp_disp = rapid_info["greet_stops_jp_disp"]
            greet_stops_en_speech = rapid_info["greet_stops_en_speech"]
            greet_stops_en_disp = rapid_info["greet_stops_en_disp"]
        elif len(remaining_stops) >= 2:
            mid_jp_sp = "、".join([get_station_jp_speech(s, kana_map) for s in remaining_stops[:-1]])
            last_jp_sp = get_station_jp_speech(remaining_stops[-1], kana_map)
            greet_stops_jp = f"停車駅は、{mid_jp_sp}、終点、{last_jp_sp}です。"

            mid_jp_dp = "、".join(remaining_stops[:-1])
            greet_stops_jp_disp = f"停車駅は{mid_jp_dp}、終点{remaining_stops[-1]}です。"

            mid_en_sp = ", ".join([get_station_en_speech(s) for s in remaining_stops[:-1]])
            last_en_sp = get_station_en_speech(remaining_stops[-1])
            greet_stops_en_speech = f"This train stops at {mid_en_sp}, and {last_en_sp}."

            mid_en_dp = ", ".join([get_station_en_display(s) for s in remaining_stops[:-1]])
            last_en_dp = get_station_en_display(remaining_stops[-1])
            greet_stops_en_disp = f"This train stops at {mid_en_dp}, and {last_en_dp}."

    manner_jp = ""
    manner_en_speech = ""
    manner_en_disp = ""
    if include_manner:
        manner_jp = "お客様にお願いいたします。車内では、携帯電話をマナーモードに設定の上、通話はお控えください。ご協力お願いいたします。"
        manner_en_speech = "Please set your mobile phone to silent mode and refrain from talking on the phone. Thank you for your cooperation."
        manner_en_disp = manner_en_speech

    next_jp = f"次は、{sta_jp_speech}、{sta_jp_speech}です。{tr_jp_speech}"
    next_jp_disp = f"次は、{next_sta}、{next_sta}です。{tr_jp_disp}"
    next_en_speech = f"The next station is {sta_en_speech}, {num_speech}.{tr_en_speech}"
    next_en_disp = f"The next station is {sta_en_disp}, {num_code}.{tr_en_disp}"

    closing_jp = ""
    closing_jp_disp = ""
    closing_en_speech = ""
    closing_en_disp = ""
    if is_terminal or is_major:
        closing_jp = f" 本日も、{line_jp_speech}をご利用いただきまして、ありがとうございました。"
        closing_jp_disp = f" 本日も{line_jp_disp}をご利用いただきましてありがとうございました。"
        closing_en_speech = f" Thank you for riding the {line_en_speech}."
        closing_en_disp = f" Thank you for riding the {line_en_disp}."

    r_soon_jp = rapid_info["soon_jp"]
    r_soon_jp_disp = rapid_info["soon_jp_disp"]
    r_soon_en_sp = rapid_info["soon_en_speech"]
    r_soon_en_dp = rapid_info["soon_en_disp"]

    if is_terminal:
        soon_jp = f"まもなく、終点、{sta_jp_speech}、{sta_jp_speech}です。{tr_jp_speech}{closing_jp}"
        soon_jp_disp = f"まもなく終点、{next_sta}、{next_sta}です。{tr_jp_disp}{closing_jp_disp}"
        soon_en_speech = f"Arriving at {sta_en_speech}, {num_speech}, the last stop.{tr_en_speech}{closing_en_speech}"
        soon_en_disp = f"Arriving at {sta_en_disp}, {num_code}, the last stop.{tr_en_disp}{closing_en_disp}"
        soon_min_jp = f"まもなく、終点、{sta_jp_speech}です。{tr_jp_speech}{closing_jp}"
        soon_min_jp_disp = f"まもなく終点、{next_sta}です。{tr_jp_disp}{closing_jp_disp}"
        soon_min_en_speech = f"Arriving at {sta_en_speech}, {num_speech}, the last stop.{tr_en_speech}"
        soon_min_en_disp = f"Arriving at {sta_en_disp}, {num_code}, the last stop.{tr_en_disp}"
    else:
        soon_jp = f"まもなく、{sta_jp_speech}、{sta_jp_speech}です。{tr_jp_speech}{r_soon_jp}{closing_jp}"
        soon_jp_disp = f"まもなく、{next_sta}、{next_sta}です。{tr_jp_disp}{r_soon_jp_disp}{closing_jp_disp}"
        soon_en_speech = f"Arriving at {sta_en_speech}, {num_speech}.{tr_en_speech}{r_soon_en_sp}{closing_en_speech}"
        soon_en_disp = f"Arriving at {sta_en_disp}, {num_code}.{tr_en_disp}{r_soon_en_dp}{closing_en_disp}"
        soon_min_jp = f"まもなく、{sta_jp_speech}です。{tr_jp_speech}{r_soon_jp}"
        soon_min_jp_disp = f"まもなく、{next_sta}です。{tr_jp_disp}{r_soon_jp_disp}"
        soon_min_en_speech = f"Arriving at {sta_en_speech}, {num_speech}.{tr_en_speech}{r_soon_en_sp}"
        soon_min_en_disp = f"Arriving at {sta_en_disp}, {num_code}.{tr_en_disp}{r_soon_en_dp}"

    return {
        "greet_basic_jp": greet_basic_jp,
        "greet_basic_jp_disp": greet_basic_jp_disp,
        "greet_basic_en_speech": greet_basic_en_speech,
        "greet_basic_en_disp": greet_basic_en_disp,
        "greet_stops_jp": greet_stops_jp,
        "greet_stops_jp_disp": greet_stops_jp_disp,
        "greet_stops_en_speech": greet_stops_en_speech,
        "greet_stops_en_disp": greet_stops_en_disp,
        "manner_jp": manner_jp,
        "manner_en_speech": manner_en_speech,
        "manner_en_disp": manner_en_disp,
        "next_jp": next_jp,
        "next_jp_disp": next_jp_disp,
        "next_en_speech": next_en_speech,
        "next_en_disp": next_en_disp,
        "soon_jp": soon_jp,
        "soon_jp_disp": soon_jp_disp,
        "soon_en_speech": soon_en_speech,
        "soon_en_disp": soon_en_disp,
        "soon_min_jp": soon_min_jp,
        "soon_min_jp_disp": soon_min_jp_disp,
        "soon_min_en_speech": soon_min_en_speech,
        "soon_min_en_disp": soon_min_en_disp,
    }


async def _synthesize_edge_tts_b64(text: str, voice: str, rate: str = "+0%") -> str:
    if not text.strip():
        return ""
    communicate = edge_tts.Communicate(text, voice=voice, rate=rate)
    audio_bytes = bytearray()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_bytes.extend(chunk["data"])
    return base64.b64encode(bytes(audio_bytes)).decode("ascii")


async def _generate_segment_audio_bundle(scripts: dict) -> dict:
    jp_voice = "ja-JP-NanamiNeural"
    en_voice = "en-US-JennyNeural"
    keys = [
        ("greet_basic_jp", scripts["greet_basic_jp"], jp_voice, "+3%"),
        ("greet_basic_en", scripts["greet_basic_en_speech"], en_voice, "+0%"),
        ("greet_stops_jp", scripts["greet_stops_jp"], jp_voice, "+5%"),
        ("greet_stops_en", scripts["greet_stops_en_speech"], en_voice, "+0%"),
        ("manner_jp", scripts["manner_jp"], jp_voice, "+2%"),
        ("manner_en", scripts["manner_en_speech"], en_voice, "+0%"),
        ("next_jp", scripts["next_jp"], jp_voice, "+5%"),
        ("next_en", scripts["next_en_speech"], en_voice, "+0%"),
        ("soon_jp", scripts["soon_jp"], jp_voice, "+5%"),
        ("soon_en", scripts["soon_en_speech"], en_voice, "+0%"),
        ("soon_min_jp", scripts["soon_min_jp"], jp_voice, "+12%"),
        ("soon_min_en", scripts["soon_min_en_speech"], en_voice, "+8%"),
    ]
    results = await asyncio.gather(*[
        _synthesize_edge_tts_b64(txt, voice, rate) for _, txt, voice, rate in keys
    ])
    return {k: res for (k, _, _, _), res in zip(keys, results)}


@st.cache_data(show_spinner=False)
def get_cached_edge_audio(scripts_json: str) -> dict:
    scripts = json.loads(scripts_json)
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_generate_segment_audio_bundle(scripts))
    finally:
        loop.close()


LCD_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: "Hiragino Kaku Gothic ProN", "Yu Gothic", "Meiryo", "Noto Sans JP", sans-serif; }
  body { background: transparent; color: #111827; padding: 4px; }

  .lcd-viewport { width: 100%; max-width: 1000px; margin: 0 auto; overflow: hidden; position: relative; }
  .lcd-screen {
    width: 1000px;
    transform-origin: top left;
    border-radius: 10px;
    overflow: hidden;
    border: 4px solid #1E293B;
    box-shadow: 0 10px 26px rgba(15, 23, 42, 0.24);
    background: linear-gradient(180deg, #F6F8FF 0%, #E7EEFF 52%, #DCE6FF 100%);
    color: #0F172A;
    user-select: none;
  }

  .tv-header {
    background: linear-gradient(180deg, #F7F9FF 0%, #E6ECFA 100%);
    border-bottom: 5px solid var(--line-color);
    padding: 10px 20px 8px 16px;
    position: relative;
    transition: border-color 0.5s ease;
  }
  .tv-top-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 6px; }
  .tv-top-left { display: flex; align-items: baseline; flex-wrap: nowrap; gap: 12px; min-width: 0; flex: 1; }
  .type-badge {
    display: inline-flex; align-items: center; justify-content: center;
    min-width: 158px; padding: 4px 14px; border-radius: 6px;
    background: var(--type-color, #153896); color: #FFFFFF;
    font-size: 25px; font-weight: 800; letter-spacing: 0.08em; line-height: 1.15; flex-shrink: 0;
    box-shadow: inset 0 -2px 0 rgba(0,0,0,0.2);
  }
  .type-badge.en-mode { font-size: 22px; letter-spacing: 0.03em; }
  .top-through { font-size: 20px; font-weight: 700; color: #1E293B; white-space: nowrap; }
  .top-dest-wrap { display: flex; align-items: baseline; gap: 6px; min-width: 0; white-space: nowrap; }
  .top-dest-name { font-size: 30px; font-weight: 800; color: #0F172A; letter-spacing: 0.04em; }
  .top-dest-name.md { font-size: 25px; }
  .top-dest-name.sm { font-size: 21px; }
  .top-dest-suffix { font-size: 21px; font-weight: 700; color: #1E293B; }

  .car-box { display: inline-flex; align-items: flex-end; gap: 4px; flex-shrink: 0; }
  .car-num {
    display: inline-flex; align-items: center; justify-content: center;
    width: 44px; height: 40px; background: #22262E; color: #FFFFFF;
    font-family: "Arial Black", "Helvetica Neue", Arial, sans-serif;
    font-size: 29px; font-weight: 900; border-radius: 6px; line-height: 1;
  }
  .car-unit { font-size: 14px; font-weight: 800; color: #334155; padding-bottom: 3px; }

  .tv-main-row { display: flex; align-items: center; min-height: 82px; gap: 16px; }
  .tv-status-area {
    width: 170px; flex-shrink: 0; display: flex; align-items: flex-end; justify-content: center;
    height: 74px; padding-bottom: 4px; position: relative; overflow: hidden;
  }
  .tv-status-area::before {
    content: ""; position: absolute; inset: 4px 12px;
    background: linear-gradient(135deg, rgba(148,163,184,0.16) 0%, rgba(148,163,184,0.04) 100%);
    clip-path: polygon(25% 0%, 100% 0%, 75% 100%, 0% 100%); pointer-events: none;
  }
  .tv-status-text { position: relative; font-size: 27px; font-weight: 800; color: #0F172A; letter-spacing: 0.04em; white-space: nowrap; }
  .tv-status-text.en { font-size: 21px; letter-spacing: 0.01em; }

  .tv-num-badge {
    width: 68px; height: 72px; flex-shrink: 0; background: #FFFFFF;
    border: 6px solid var(--line-color); border-radius: 9px;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    transition: border-color 0.5s ease;
  }
  .tv-num-badge .p { font-family: "Arial Black", Arial, sans-serif; font-size: 16px; font-weight: 900; color: #0F172A; line-height: 1; }
  .tv-num-badge .n { font-family: "Arial Black", Arial, sans-serif; font-size: 32px; font-weight: 900; color: #0F172A; line-height: 1; margin-top: 2px; }

  .tv-station-wrap { flex: 1; min-width: 0; display: flex; align-items: center; justify-content: center; padding: 0 12px; }
  .tv-station-name {
    font-size: 62px; font-weight: 800; color: #090D16; line-height: 1.08;
    letter-spacing: 0.14em; text-align: center; white-space: nowrap;
    transition: opacity 0.22s ease, transform 0.22s ease;
  }
  .tv-station-name.short2 { letter-spacing: 0.72em; padding-left: 0.72em; }
  .tv-station-name.short3 { letter-spacing: 0.36em; padding-left: 0.36em; }
  .tv-station-name.md { font-size: 50px; letter-spacing: 0.08em; }
  .tv-station-name.sm { font-size: 40px; letter-spacing: 0.04em; }
  .tv-station-name.xs { font-size: 31px; letter-spacing: 0.02em; }
  .tv-station-name.fade { opacity: 0; transform: translateY(6px); }

  .tv-body { height: 382px; position: relative; display: flex; flex-direction: column; }

  /* ページ1: 路線図 */
  .page-route { flex: 1; display: flex; flex-direction: column; padding: 8px 18px 8px 14px; position: relative; }
  .route-stage { flex: 1; display: flex; flex-direction: column; justify-content: flex-start; position: relative; }
  .cols-grid { display: grid; grid-template-columns: 90px repeat(var(--sta-cols, 5), minmax(0, 1fr)); width: 100%; align-items: end; }
  .names-row { height: 196px; padding-bottom: 5px; }
  .left-line-label {
    display: flex; flex-direction: column; justify-content: flex-end; align-items: center;
    padding: 0 4px 6px 0; font-size: 16px; font-weight: 800; color: #1E293B;
    text-align: center; line-height: 1.25; word-break: break-word;
  }
  .sta-head-cell { display: flex; flex-direction: column; align-items: center; justify-content: flex-end; height: 100%; position: relative; }
  .sta-vert-name {
    writing-mode: vertical-rl; text-orientation: upright; font-size: 34px; font-weight: 800;
    color: #0F172A; line-height: 1.0; letter-spacing: 0.06em; max-height: 170px;
    white-space: nowrap;
    display: flex; align-items: center; justify-content: center; margin-bottom: 5px;
  }
  .page-route.dense-cols .sta-vert-name { font-size: 28px; }
  .sta-vert-name.len2 { letter-spacing: 0.52em; padding-top: 0.2em; }
  .sta-vert-name.len3 { letter-spacing: 0.22em; }
  .sta-vert-name.len5, .page-route.dense-cols .sta-vert-name.len5 { font-size: 25px; letter-spacing: 0.02em; }
  .sta-vert-name.len6, .page-route.dense-cols .sta-vert-name.len6 { font-size: 22px; letter-spacing: 0.0em; }
  .sta-vert-name.len7, .page-route.dense-cols .sta-vert-name.len7 { font-size: 20px; letter-spacing: -0.02em; }
  .sta-vert-name .vert-bar { text-orientation: mixed; }
  .sta-vert-name.skip-sta { color: #94A3B8; font-weight: 700; }
  .sta-vert-name.passed { color: #9CA3AF; }

  .sta-en-slant-wrap { width: 100%; height: 160px; position: relative; margin-bottom: 5px; }
  .sta-en-slant {
    position: absolute; bottom: 8px; left: 44%; transform-origin: left bottom;
    transform: rotate(-44deg); font-size: 21px; font-weight: 800; color: #0F172A; white-space: nowrap;
  }
  .page-route.dense-cols .sta-en-slant { font-size: 18px; }
  .sta-en-slant.sm { font-size: 16px; }
  .sta-en-slant.skip-sta { color: #94A3B8; font-weight: 700; }
  .sta-en-slant.passed { color: #9CA3AF; }

  .sta-mini-code { font-family: "Arial Black", Arial, sans-serif; font-size: 15.5px; font-weight: 900; color: #0F172A; line-height: 1.1; }
  .sta-mini-code.skip-sta { color: #94A3B8; }
  .sta-mini-code.passed { color: #9CA3AF; }

  .bar-row { height: 54px; position: relative; align-items: center; }
  .bar-unit-cell { height: 54px; display: flex; align-items: center; justify-content: flex-end; padding-right: 2px; }
  .bar-arrow-tip {
    width: 84px; height: 54px; background: var(--tip-color, var(--line-color));
    clip-path: polygon(26% 0%, 100% 0%, 100% 100%, 26% 100%, 0% 50%);
    display: flex; align-items: center; justify-content: center; padding-left: 16px;
    color: #FFFFFF; font-size: 18px; font-weight: 800; text-shadow: 0 1px 2px rgba(0,0,0,0.4);
  }
  .bar-sta-cell { height: 54px; position: relative; display: flex; align-items: center; justify-content: center; }
  .bar-half-left, .bar-half-right { position: absolute; top: 0; height: 100%; width: 50.6%; z-index: 1; }
  .bar-half-left { left: -0.3%; }
  .bar-half-right { right: -0.3%; }

  .bar-eta-box {
    position: relative; z-index: 3; min-width: 58px; height: 40px; padding: 0 8px;
    background: #FFFFFF; border-radius: 7px; display: flex; align-items: center; justify-content: center;
    font-family: "Arial Black", "Helvetica Neue", Arial, sans-serif; font-size: 29px; font-weight: 900;
    color: #0F172A; box-shadow: 0 1px 4px rgba(0,0,0,0.24); font-variant-numeric: tabular-nums;
  }
  .bar-eta-box.next-stop { background: #FEF08A; border: 3px solid #D97706; color: #0F172A; }
  .bar-passed-dot { position: relative; z-index: 3; width: 32px; height: 32px; border-radius: 50%; background: #E2E8F0; border: 3px solid #CBD5E1; }

  .bar-here-dot {
    position: relative; z-index: 4; width: 42px; height: 42px; border-radius: 50%;
    background: radial-gradient(circle at 35% 30%, #FEF08A 0%, #EAB308 70%, #CA8A04 100%);
    border: 4px solid #FFFFFF;
    box-shadow: 0 0 0 3px rgba(234, 179, 8, 0.55), 0 2px 6px rgba(0,0,0,0.3);
    animation: herePulse 1.6s ease-in-out infinite;
  }
  @keyframes herePulse {
    0%, 100% { box-shadow: 0 0 0 2px rgba(234, 179, 8, 0.7), 0 2px 6px rgba(0,0,0,0.3); }
    50% { box-shadow: 0 0 0 7px rgba(234, 179, 8, 0.15), 0 2px 6px rgba(0,0,0,0.3); }
  }

  .bar-skip-mark { position: relative; z-index: 3; display: inline-flex; align-items: center; justify-content: center; }
  .bar-skip-mark svg { width: 22px; height: 32px; display: block; }

  .train-pos-chevron {
    position: absolute; right: -24px; top: 50%; transform: translateY(-50%);
    z-index: 6; pointer-events: none; display: flex; align-items: center;
    animation: trainChevSlide 1.35s ease-in-out infinite;
  }
  .train-pos-chevron.at-stop { right: auto; left: -18px; animation: trainChevPulse 1.4s ease-in-out infinite; }
  .train-pos-chevron svg { width: 48px; height: 48px; filter: drop-shadow(0 1px 3px rgba(0,0,0,0.45)); }
  @keyframes trainChevSlide { 0%, 100% { transform: translate(3px, -50%); opacity: 1; } 50% { transform: translate(-5px, -50%); opacity: 0.78; } }
  @keyframes trainChevPulse { 0%, 100% { transform: translate(0, -50%); opacity: 1; } 50% { transform: translate(-3px, -50%); opacity: 0.55; } }

  .mini-tr-row { margin-top: 8px; align-items: start; }
  .mini-tr-cell { display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 0 3px; }
  .mini-tr-item { display: flex; align-items: center; gap: 5px; max-width: 100%; }
  .mini-tr-sq {
    width: 20px; height: 20px; border-radius: 4px; flex-shrink: 0;
    display: inline-flex; align-items: center; justify-content: center;
    font-family: "Arial Black", Arial, sans-serif; font-size: 10px; font-weight: 900;
    color: #FFFFFF; text-shadow: 0 1px 1px rgba(0,0,0,0.4);
  }
  .mini-tr-name { font-size: 13.5px; font-weight: 700; color: #1E293B; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 122px; }
  .switch-chip { font-size: 12px; font-weight: 800; color: #FFFFFF; padding: 1px 7px; border-radius: 4px; margin-bottom: 2px; white-space: nowrap; }

  .route-footnote { position: absolute; right: 16px; bottom: 6px; font-size: 12px; font-weight: 600; color: #475569; text-align: right; line-height: 1.3; }
  .route-facility-note {
    position: absolute; left: 16px; bottom: 6px; font-size: 13px; font-weight: 700; color: #1E3A8A;
    background: rgba(255,255,255,0.78); padding: 3px 11px; border-radius: 5px; border: 1px solid #BFDBFE;
  }

  /* ページ2: のりかえ */
  .page-transfer { flex: 1; display: none; flex-direction: column; }
  .transfer-banner {
    text-align: center; font-size: 25px; font-weight: 700; color: #0F172A; padding: 7px 0;
    border-bottom: 2px solid #94A3B8; background: rgba(255,255,255,0.45); letter-spacing: 0.04em;
  }
  .transfer-stage { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 14px 36px; gap: 14px; }
  .transfer-grid { display: grid; justify-content: center; align-items: center; gap: 24px 48px; width: auto; max-width: 920px; }
  .transfer-grid.cols-1 { grid-template-columns: max-content; }
  .transfer-grid.cols-2 { grid-template-columns: repeat(2, minmax(290px, max-content)); }
  .transfer-grid.cols-3 { grid-template-columns: repeat(3, minmax(240px, max-content)); gap: 22px 30px; }
  .transfer-grid.cols-4 { grid-template-columns: repeat(4, minmax(195px, max-content)); gap: 18px 20px; }
  .tv-tr-card { display: flex; align-items: center; gap: 14px; }
  .tv-tr-icon {
    width: 60px; height: 60px; border-radius: 9px; flex-shrink: 0;
    display: flex; align-items: center; justify-content: center;
    font-family: "Arial Black", Arial, sans-serif; font-size: 27px; font-weight: 900;
    color: #FFFFFF; text-shadow: 0 1px 3px rgba(0,0,0,0.35); box-shadow: 0 2px 6px rgba(0,0,0,0.18);
  }
  .tv-tr-text-jp { font-size: 30px; font-weight: 800; color: #0F172A; line-height: 1.15; white-space: nowrap; }
  .tv-tr-text-en { font-size: 17px; font-weight: 600; color: #334155; margin-top: 2px; white-space: nowrap; }
  .transfer-grid.compact .tv-tr-icon { width: 48px; height: 48px; font-size: 21px; }
  .transfer-grid.compact .tv-tr-text-jp { font-size: 24px; }
  .transfer-grid.compact .tv-tr-text-en { font-size: 14px; }
  .tv-tr-walk { display: inline-block; margin-left: 6px; font-size: 11px; font-weight: 800; background: #DCFCE7; color: #166534; padding: 2px 7px; border-radius: 4px; vertical-align: middle; }
  .tv-through-notice { background: #FEF3C7; border: 1.5px solid #F59E0B; color: #92400E; padding: 6px 16px; border-radius: 6px; font-size: 15px; font-weight: 800; }
  .tv-facility-banner { background: rgba(255,255,255,0.75); border: 1px solid #93C5FD; color: #1E3A8A; padding: 6px 18px; border-radius: 6px; font-size: 15px; font-weight: 700; }

  /* ページ3: ドア開アニメーション（到着時1回表示） */
  .page-door { flex: 1; display: none; flex-direction: column; background: linear-gradient(180deg, #F4F7FC 0%, #E2EAF8 100%); }
  .door-banner { text-align: center; font-size: 24px; font-weight: 800; color: #0F172A; padding: 7px 0; border-bottom: 2px solid #94A3B8; background: rgba(255,255,255,0.55); }
  .door-stage { flex: 1; display: flex; align-items: center; justify-content: center; gap: 44px; padding: 16px 38px; }
  .door-frame-outer {
    width: 320px; height: 255px; flex-shrink: 0; background: #CBD5E1; border: 5px solid #334155;
    border-radius: 10px; padding: 10px 14px 12px 14px; display: flex; flex-direction: column;
    box-shadow: 0 6px 16px rgba(15,23,42,0.18);
  }
  .door-lamp-bar { height: 16px; display: flex; align-items: center; justify-content: center; gap: 10px; margin-bottom: 6px; }
  .door-lamp-led { width: 44px; height: 8px; border-radius: 999px; background: #64748B; }
  .door-frame-outer.active-open .door-lamp-led,
  .door-frame-outer.pre-open .door-lamp-led { background: #EF4444; box-shadow: 0 0 10px #EF4444; animation: ledBlink 0.7s infinite; }
  @keyframes ledBlink { 0%, 100% { opacity: 1; } 50% { opacity: 0.35; } }
  .door-aperture {
    flex: 1; position: relative; overflow: hidden;
    background: linear-gradient(180deg, #E2E8F0 0%, #F8FAFC 65%, #CBD5E1 100%);
    border: 3px solid #475569; border-radius: 4px; display: flex; align-items: center; justify-content: center;
  }
  .platform-sign {
    text-align: center; padding: 10px 16px; background: #FFFFFF;
    border-top: 7px solid var(--line-color); border-bottom: 4px solid #334155;
    border-radius: 4px; box-shadow: 0 3px 10px rgba(0,0,0,0.16); min-width: 170px;
  }
  .platform-sign-code { font-family: "Arial Black", Arial, sans-serif; font-size: 13px; font-weight: 900; color: var(--line-color); }
  .platform-sign-name { font-size: 26px; font-weight: 900; color: #0F172A; margin-top: 2px; }
  .platform-sign-en { font-size: 12px; font-weight: 700; color: #475569; }
  .door-leaf {
    position: absolute; top: 0; bottom: 0; width: 50%;
    background: linear-gradient(90deg, #D8E0EA 0%, #EEF2F7 50%, #CBD5E1 100%);
    border: 2px solid #475569; display: flex; flex-direction: column; align-items: center;
    padding-top: 16px; transition: transform 1.15s cubic-bezier(0.25, 0.8, 0.25, 1); z-index: 3;
  }
  .door-leaf.left { left: 0; border-right: 3px solid #334155; }
  .door-leaf.right { right: 0; border-left: 3px solid #334155; }
  .door-window { width: 72%; height: 54%; background: linear-gradient(135deg, #93C5FD 0%, #DBEAFE 55%, #BFDBFE 100%); border: 3px solid #475569; border-radius: 6px; }
  .door-stripe { position: absolute; bottom: 24px; left: 0; right: 0; height: 12px; background: var(--line-color); }
  .door-frame-outer.active-open .door-leaf.left { transform: translateX(-86%); }
  .door-frame-outer.active-open .door-leaf.right { transform: translateX(86%); }
  .door-arrows-overlay { position: absolute; inset: 0; z-index: 5; display: flex; align-items: center; justify-content: center; gap: 28px; pointer-events: none; transition: opacity 0.35s ease; }
  .door-frame-outer.active-open .door-arrows-overlay { opacity: 0; }
  .door-arrow-pill { font-size: 36px; font-weight: 900; color: #DC2626; text-shadow: 0 0 8px #FFFFFF, 0 0 4px #FFFFFF; animation: doorArrowPulse 1.0s infinite; }
  @keyframes doorArrowPulse { 0%, 100% { transform: scale(1); opacity: 0.95; } 50% { transform: scale(1.16); opacity: 0.45; } }
  .door-info-col { flex: 1; display: flex; flex-direction: column; gap: 12px; }
  .door-side-pill {
    display: inline-flex; align-items: center; gap: 8px; align-self: flex-start;
    padding: 6px 18px; border-radius: 999px; font-size: 20px; font-weight: 900;
    color: #FFFFFF; background: #DC2626; box-shadow: 0 2px 6px rgba(220,38,38,0.35);
  }
  .door-side-pill.opposite { background: #1D4ED8; box-shadow: 0 2px 6px rgba(29,78,216,0.35); }
  .door-msg-jp { font-size: 34px; font-weight: 900; color: #0F172A; line-height: 1.28; }
  .door-msg-en { font-size: 22px; font-weight: 700; color: #1E3A8A; line-height: 1.3; }
  .door-caution { margin-top: 4px; font-size: 16px; font-weight: 700; color: #475569; background: rgba(255,255,255,0.75); border-left: 5px solid #F59E0B; padding: 6px 12px; border-radius: 4px; }

  /* ページ4: マナーモード */
  .page-manner { flex: 1; display: none; align-items: center; justify-content: center; padding: 26px 46px; gap: 44px; background: linear-gradient(180deg, #EBEEF4 0%, #E1E5ED 100%); }
  .manner-icon-box { width: 210px; height: 210px; flex-shrink: 0; background: #1B3B96; border-radius: 24px; display: flex; align-items: center; justify-content: center; box-shadow: 0 6px 16px rgba(15,23,42,0.2); }
  .manner-text-box { flex: 1; display: flex; flex-direction: column; gap: 14px; }
  .manner-title-jp, .manner-body-jp { font-size: 31px; font-weight: 800; color: #0F172A; line-height: 1.35; }
  .manner-body-en { font-size: 25px; font-weight: 700; color: #1B3B96; line-height: 1.35; }

  /* 外側パネル */
  .external-dock { width: 100%; max-width: 1000px; margin: 10px auto 0 auto; display: flex; flex-direction: column; gap: 8px; }
  .status-strip { background: #0F172A; color: #E2E8F0; border-radius: 10px; padding: 9px 12px; display: flex; flex-direction: column; gap: 6px; }
  .status-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 10px; font-size: 12px; }
  .status-metrics { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; font-weight: 700; }
  .metric-chip { background: #1E293B; border: 1px solid #334155; padding: 2px 9px; border-radius: 999px; color: #38BDF8; font-variant-numeric: tabular-nums; }
  .audio-lamp { font-size: 11.5px; font-weight: 700; padding: 2px 9px; border-radius: 999px; background: #334155; color: #94A3B8; }
  .audio-lamp.active { background: #16A34A; color: #FFFFFF; box-shadow: 0 0 8px rgba(22,163,74,0.7); }
  .audio-lamp.ready { background: #0369A1; color: #E0F2FE; }
  .progress-track { width: 100%; height: 4px; background: #334155; border-radius: 999px; overflow: hidden; }
  .progress-fill { height: 100%; width: 0%; background: var(--line-color); transition: width 0.2s linear; }
  .subtitle-line { display: flex; align-items: flex-start; gap: 8px; font-size: 12.5px; line-height: 1.45; }
  .sub-tag { background: #38BDF8; color: #0F172A; font-weight: 800; font-size: 11px; padding: 2px 7px; border-radius: 4px; flex-shrink: 0; margin-top: 1px; }

  .control-bar { display: flex; flex-direction: column; gap: 8px; background: #FFFFFF; padding: 10px 12px; border-radius: 10px; border: 1px solid #CBD5E1; }
  .btn-group { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
  .opt-group { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; font-size: 12.5px; font-weight: 600; color: #334155; }
  button { border: none; border-radius: 7px; padding: 8px 11px; font-size: 12.5px; font-weight: 700; cursor: pointer; transition: transform 0.1s, opacity 0.2s; }
  button:active { transform: scale(0.97); }
  button:disabled { opacity: 0.4; cursor: not-allowed; }
  .btn-depart { background: #16A34A; color: #FFFFFF; }
  .btn-next { background: #2563EB; color: #FFFFFF; }
  .btn-idle-ann { background: #7C3AED; color: #FFFFFF; }
  .btn-view { background: #0F766E; color: #FFFFFF; }
  .btn-door { background: #B91C1C; color: #FFFFFF; }
  .btn-skip-soon { background: #F59E0B; color: #FFFFFF; }
  .btn-skip-sta { background: #0EA5E9; color: #FFFFFF; }
  .btn-prev-sta { background: #64748B; color: #FFFFFF; }
  .btn-reset { background: #E2E8F0; color: #334155; }

  @media (max-width: 600px) {
    body { padding: 2px; }
    button { padding: 7px 9px; font-size: 11.5px; }
    .subtitle-line { font-size: 12px; }
  }
</style>
</head>
<body>

<div class="lcd-viewport" id="lcdViewport">
  <div class="lcd-screen" id="lcdScreen">
    <div class="tv-header">
      <div class="tv-top-row">
        <div class="tv-top-left">
          <div class="type-badge" id="typeBadge">各駅停車</div>
          <div class="top-through" id="topThrough"></div>
          <div class="top-dest-wrap">
            <span class="top-dest-name" id="topDestName">---</span>
            <span class="top-dest-suffix" id="topDestSuffix">ゆき</span>
          </div>
        </div>
        <div class="car-box">
          <span class="car-num" id="carNum">2</span>
          <span class="car-unit" id="carUnit">号車</span>
        </div>
      </div>

      <div class="tv-main-row">
        <div class="tv-status-area"><div class="tv-status-text" id="statusText">ただいま</div></div>
        <div class="tv-num-badge">
          <div class="p" id="headerNumPrefix">--</div>
          <div class="n" id="headerNumVal">00</div>
        </div>
        <div class="tv-station-wrap"><div class="tv-station-name" id="stationMain">---</div></div>
      </div>
    </div>

    <div class="tv-body">
      <div class="page-route" id="pageRoute">
        <div class="route-stage">
          <div class="cols-grid names-row" id="namesRow"></div>
          <div class="cols-grid bar-row" id="barRow"></div>
          <div class="cols-grid mini-tr-row" id="miniTrRow"></div>
        </div>
        <div class="route-facility-note" id="routeFacilityNote" style="display:none;"></div>
        <div class="route-footnote" id="routeFootnote">運転状況により、<br>多少時間は異なります。</div>
      </div>

      <div class="page-transfer" id="pageTransfer">
        <div class="transfer-banner" id="transferBanner">のりかえ / Transfer</div>
        <div class="transfer-stage">
          <div class="tv-through-notice" id="tvThroughNotice" style="display:none;"></div>
          <div class="transfer-grid" id="transferGrid"></div>
          <div class="tv-facility-banner" id="tvFacilityBanner" style="display:none;"></div>
        </div>
      </div>

      <div class="page-door" id="pageDoor">
        <div class="door-banner" id="doorBanner">ドアのご案内 / Door Information</div>
        <div class="door-stage">
          <div class="door-frame-outer pre-open" id="doorFrameOuter">
            <div class="door-lamp-bar"><div class="door-lamp-led"></div><div class="door-lamp-led"></div></div>
            <div class="door-aperture">
              <div class="platform-sign">
                <div class="platform-sign-code" id="doorPlatCode">KG-01</div>
                <div class="platform-sign-name" id="doorPlatName">駅名</div>
                <div class="platform-sign-en" id="doorPlatEn">Station</div>
              </div>
              <div class="door-leaf left"><div class="door-window"></div><div class="door-stripe"></div></div>
              <div class="door-leaf right"><div class="door-window"></div><div class="door-stripe"></div></div>
              <div class="door-arrows-overlay"><span class="door-arrow-pill">◀</span><span class="door-arrow-pill">▶</span></div>
            </div>
          </div>
          <div class="door-info-col">
            <div class="door-side-pill" id="doorSidePill">◀ こちら側（左側）が開きます</div>
            <div class="door-msg-jp" id="doorMsgJp">こちら側のドアが<br>開きます</div>
            <div class="door-msg-en" id="doorMsgEn">The doors on the left side will open.</div>
            <div class="door-caution" id="doorCaution">⚠️ 開くドアと足元にご注意ください / Please watch the opening doors and your step.</div>
          </div>
        </div>
      </div>

      <div class="page-manner" id="pageManner">
        <div class="manner-icon-box">
          <svg viewBox="0 0 200 200" width="186" height="186" xmlns="http://www.w3.org/2000/svg">
            <g transform="rotate(-14 55 108)">
              <rect x="30" y="42" width="44" height="114" rx="8" fill="none" stroke="#FFFFFF" stroke-width="5"/>
              <rect x="38" y="54" width="28" height="36" rx="2" fill="#FFFFFF" opacity="0.22" stroke="#FFFFFF" stroke-width="2.5"/>
              <circle cx="44" cy="105" r="3" fill="#FFFFFF"/><circle cx="52" cy="105" r="3" fill="#FFFFFF"/><circle cx="60" cy="105" r="3" fill="#FFFFFF"/>
              <circle cx="44" cy="116" r="3" fill="#FFFFFF"/><circle cx="52" cy="116" r="3" fill="#FFFFFF"/><circle cx="60" cy="116" r="3" fill="#FFFFFF"/>
              <circle cx="44" cy="127" r="3" fill="#FFFFFF"/><circle cx="52" cy="127" r="3" fill="#FFFFFF"/><circle cx="60" cy="127" r="3" fill="#FFFFFF"/>
              <circle cx="44" cy="138" r="3" fill="#FFFFFF"/><circle cx="52" cy="138" r="3" fill="#FFFFFF"/><circle cx="60" cy="138" r="3" fill="#FFFFFF"/>
            </g>
            <path d="M 18 76 Q 10 92 16 108" fill="none" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
            <path d="M 24 128 Q 20 142 26 154" fill="none" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
            <g transform="rotate(14 145 106)">
              <rect x="116" y="40" width="58" height="118" rx="9" fill="none" stroke="#FFFFFF" stroke-width="5"/>
              <rect x="123" y="53" width="44" height="86" rx="2" fill="#FFFFFF" opacity="0.22" stroke="#FFFFFF" stroke-width="2.5"/>
              <circle cx="145" cy="149" r="3.5" fill="#FFFFFF"/>
            </g>
            <path d="M 180 62 Q 190 78 184 96" fill="none" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
            <path d="M 176 122 Q 184 136 178 150" fill="none" stroke="#FFFFFF" stroke-width="4" stroke-linecap="round"/>
            <circle cx="100" cy="106" r="46" fill="#FFFFFF" stroke="#1B3B96" stroke-width="4"/>
            <text x="100" y="102" text-anchor="middle" fill="#1B3B96" font-size="22" font-weight="900">マナー</text>
            <text x="100" y="126" text-anchor="middle" fill="#1B3B96" font-size="18" font-weight="900">モード</text>
          </svg>
        </div>
        <div class="manner-text-box">
          <div class="manner-title-jp">お客様に携帯電話のお願いです</div>
          <div class="manner-body-jp">車内ではマナーモードに設定のうえ通話は<br>お控えください。ご協力をお願いいたします。</div>
          <div class="manner-body-en">Please switch your mobile phone to silent mode<br>and refrain from talking on it on the train.<br>Thank you for your cooperation.</div>
        </div>
      </div>
    </div>
  </div>
</div>

<div class="external-dock">
  <div class="status-strip">
    <div class="status-top">
      <div class="status-metrics">
        <span class="metric-chip" id="segMetric">---</span>
        <span class="metric-chip" id="remMetric">停車中</span>
        <span class="audio-lamp" id="audioLamp">🔇 待機中</span>
      </div>
      <div id="scheduleInfo" style="color:#CBD5E1;"></div>
    </div>
    <div class="progress-track"><div class="progress-fill" id="progressFill"></div></div>
    <div class="subtitle-line">
      <span class="sub-tag">自動放送</span>
      <span id="subtitleText">始発駅に停車中です。「発車する」または「🔊 停車中アナウンス」を押すと音声が有効になります。</span>
    </div>
  </div>

  <div class="control-bar">
    <div class="btn-group">
      <button class="btn-depart" id="btnDepart">🚆 発車する</button>
      <button class="btn-next" id="btnNextSeg" style="display:none;">▶ 次の駅へ発車</button>
      <button class="btn-idle-ann" id="btnIdleAnn">🔊 停車中アナウンス</button>
      <button class="btn-view" id="btnTogglePage">🖥 画面切替</button>
      <button class="btn-door" id="btnDoorSide">🚪 開くドア：左側</button>
      <button class="btn-skip-soon" id="btnSkipSoon" disabled>⏩ 到着前へ</button>
      <button class="btn-prev-sta" id="btnPrevSeg" disabled>⏮ 前駅</button>
      <button class="btn-skip-sta" id="btnSkipNext">⏭ 次駅</button>
      <button class="btn-reset" id="btnReset">↺ 最初へ</button>
    </div>
    <div class="opt-group">
      <label><input type="checkbox" id="chkAutoPage" checked /> 路線図/乗換を自動切替(3回に1回)</label>
      <label><input type="checkbox" id="chkAutoDoor" checked /> 到着時に1回ドア開アニメ表示</label>
      <label><input type="checkbox" id="chkIdleAnnounce" checked /> 始発待機1分おき案内</label>
      <label><input type="checkbox" id="chkAutoNext" /> 到着8秒後自動発車</label>
    </div>
  </div>
</div>

<script>
const DATA = __PAYLOAD_JSON__;

let segIdx = 0;
let state = "IDLE";
let startTime = 0;
let timerId = null;
let langIdx = 0;
let viewPage = "ROUTE";
let doorSide = "LEFT";
let pageHoldSec = 0;
let transferShownInSeg = false;
let autoNextTimeout = null;
let doorOpenTimeout = null;
let doorReturnTimeout = null;
let idleIntervalId = null;
let idleCountdownId = null;
let nextIdleAt = 0;
let depPlayed = false;
let mannerPlayed = false;
let soonPlayed = false;
let isSpeaking = false;
let currentPlan = null;
let audioCtx = null;
let currentSourceNode = null;
let audioUnlocked = false;
let runGeneration = 0;

/* 再利用する単一Audio要素（スマホの自動再生ブロック回避用） */
const sharedAudio = new Audio();
sharedAudio.preload = "auto";
sharedAudio.playsInline = true;
const SILENT_WAV = "data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA";
const decodedBufferCache = new Map();

const IDLE_ANNOUNCE_MS = 60000;
const ROUTE_HOLD_SEC = 12;
const TRANSFER_HOLD_SEC = 6;
const GRAY_BAR = "#A8B2C1";

const RED_CHEVRON_SVG =
  '<svg viewBox="0 0 54 48" xmlns="http://www.w3.org/2000/svg">' +
    '<polygon points="27,4 14,24 27,44 17,44 4,24 17,4" fill="#DC2626" stroke="#FFFFFF" stroke-width="3.2" stroke-linejoin="round"/>' +
    '<polygon points="48,4 35,24 48,44 38,44 25,24 38,4" fill="#DC2626" stroke="#FFFFFF" stroke-width="3.2" stroke-linejoin="round"/>' +
  '</svg>';

function getSkipMarkSvg(isPassed) {
  const stroke = isPassed ? "#E2E8F0" : "#FFFFFF";
  return '<svg viewBox="0 0 24 36" xmlns="http://www.w3.org/2000/svg">' +
    '<polyline points="18,4 6,18 18,32" fill="none" stroke="' + stroke + '" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>' +
  '</svg>';
}

const elLcdViewport = document.getElementById("lcdViewport");
const elLcdScreen = document.getElementById("lcdScreen");
const elTypeBadge = document.getElementById("typeBadge");
const elTopThrough = document.getElementById("topThrough");
const elTopDestName = document.getElementById("topDestName");
const elTopDestSuffix = document.getElementById("topDestSuffix");
const elCarUnit = document.getElementById("carUnit");
const elStatusText = document.getElementById("statusText");
const elHeaderNumPrefix = document.getElementById("headerNumPrefix");
const elHeaderNumVal = document.getElementById("headerNumVal");
const elStationMain = document.getElementById("stationMain");

const elPageRoute = document.getElementById("pageRoute");
const elPageTransfer = document.getElementById("pageTransfer");
const elPageDoor = document.getElementById("pageDoor");
const elPageManner = document.getElementById("pageManner");
const elNamesRow = document.getElementById("namesRow");
const elBarRow = document.getElementById("barRow");
const elMiniTrRow = document.getElementById("miniTrRow");
const elRouteFacilityNote = document.getElementById("routeFacilityNote");
const elRouteFootnote = document.getElementById("routeFootnote");

const elTransferBanner = document.getElementById("transferBanner");
const elTvThroughNotice = document.getElementById("tvThroughNotice");
const elTransferGrid = document.getElementById("transferGrid");
const elTvFacilityBanner = document.getElementById("tvFacilityBanner");

const elDoorFrameOuter = document.getElementById("doorFrameOuter");
const elDoorBanner = document.getElementById("doorBanner");
const elDoorPlatCode = document.getElementById("doorPlatCode");
const elDoorPlatName = document.getElementById("doorPlatName");
const elDoorPlatEn = document.getElementById("doorPlatEn");
const elDoorSidePill = document.getElementById("doorSidePill");
const elDoorMsgJp = document.getElementById("doorMsgJp");
const elDoorMsgEn = document.getElementById("doorMsgEn");
const elDoorCaution = document.getElementById("doorCaution");

const elSegMetric = document.getElementById("segMetric");
const elRemMetric = document.getElementById("remMetric");
const elProgress = document.getElementById("progressFill");
const elAudioLamp = document.getElementById("audioLamp");
const elScheduleInfo = document.getElementById("scheduleInfo");
const elSubtitle = document.getElementById("subtitleText");

const btnDepart = document.getElementById("btnDepart");
const btnNextSeg = document.getElementById("btnNextSeg");
const btnIdleAnn = document.getElementById("btnIdleAnn");
const btnTogglePage = document.getElementById("btnTogglePage");
const btnDoorSide = document.getElementById("btnDoorSide");
const btnSkipSoon = document.getElementById("btnSkipSoon");
const btnPrevSeg = document.getElementById("btnPrevSeg");
const btnSkipNext = document.getElementById("btnSkipNext");
const btnReset = document.getElementById("btnReset");
const chkAutoPage = document.getElementById("chkAutoPage");
const chkAutoDoor = document.getElementById("chkAutoDoor");
const chkIdleAnnounce = document.getElementById("chkIdleAnnounce");
const chkAutoNext = document.getElementById("chkAutoNext");

/* ===== スマホ音声ロック解除（ユーザー操作内で同期実行） ===== */
function unlockAudioSync() {
  try {
    if (!audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) audioCtx = new AC();
    }
    if (audioCtx) {
      if (audioCtx.state === "suspended") {
        audioCtx.resume().catch(() => {});
      }
      // 1サンプル無音を流してAudioContextを完全アクティブ化
      const buf = audioCtx.createBuffer(1, 1, 22050);
      const src = audioCtx.createBufferSource();
      src.buffer = buf;
      src.connect(audioCtx.destination);
      src.start(0);
    }
  } catch (e) {}

  if (!audioUnlocked) {
    audioUnlocked = true;
    try {
      sharedAudio.muted = true;
      sharedAudio.src = SILENT_WAV;
      const p = sharedAudio.play();
      if (p && typeof p.then === "function") {
        p.then(() => {
          sharedAudio.pause();
          sharedAudio.currentTime = 0;
          sharedAudio.muted = false;
        }).catch(() => {
          sharedAudio.muted = false;
        });
      } else {
        sharedAudio.muted = false;
      }
    } catch (e) {
      sharedAudio.muted = false;
    }

    try {
      if ("speechSynthesis" in window && !DATA.useEdge) {
        const u = new SpeechSynthesisUtterance(" ");
        u.volume = 0;
        window.speechSynthesis.speak(u);
      }
    } catch (e) {}

    if (!isSpeaking) {
      setAudioLamp(false, "🔈 音声OK");
    }
  }
}

document.addEventListener("pointerdown", unlockAudioSync, { passive: true });
document.addEventListener("touchstart", unlockAudioSync, { passive: true });

function fitLcdToViewport() {
  const vw = elLcdViewport.clientWidth;
  if (!vw) return;
  const scale = Math.min(1, vw / 1000);
  elLcdScreen.style.transform = "scale(" + scale + ")";
  const naturalH = elLcdScreen.offsetHeight || 540;
  elLcdViewport.style.height = Math.ceil(naturalH * scale) + "px";
}
window.addEventListener("resize", fitLcdToViewport);
if (typeof ResizeObserver !== "undefined") new ResizeObserver(fitLcdToViewport).observe(elLcdViewport);
setTimeout(fitLcdToViewport, 50);

function formatMinutesCeil(sec) {
  return String(Math.max(1, Math.ceil(Math.max(0, sec) / 60)));
}

function clearDoorTimers() {
  if (doorOpenTimeout) { clearTimeout(doorOpenTimeout); doorOpenTimeout = null; }
  if (doorReturnTimeout) { clearTimeout(doorReturnTimeout); doorReturnTimeout = null; }
}

function stopIdleAnnouncementLoop() {
  if (idleIntervalId) { clearInterval(idleIntervalId); idleIntervalId = null; }
  if (idleCountdownId) { clearInterval(idleCountdownId); idleCountdownId = null; }
  nextIdleAt = 0;
}

function setAudioLamp(active, label) {
  if (active) {
    elAudioLamp.className = "audio-lamp active";
  } else if (audioUnlocked) {
    elAudioLamp.className = "audio-lamp ready";
  } else {
    elAudioLamp.className = "audio-lamp";
  }
  elAudioLamp.textContent = label;
}

function stopAllAudio() {
  runGeneration++;
  if (currentSourceNode) {
    try { currentSourceNode.onended = null; currentSourceNode.stop(); } catch (e) {}
    currentSourceNode = null;
  }
  try {
    sharedAudio.onended = null;
    sharedAudio.onerror = null;
    sharedAudio.pause();
  } catch (e) {}
  if ("speechSynthesis" in window) {
    try { window.speechSynthesis.cancel(); } catch (e) {}
  }
  isSpeaking = false;
  if (viewPage === "MANNER") setViewPage("ROUTE");
  setAudioLamp(false, audioUnlocked ? "🔈 待機中" : "🔇 未解除");
}

function updateControlButtons() {
  btnPrevSeg.disabled = !(segIdx > 0);
  btnSkipNext.disabled = !(segIdx < DATA.segments.length - 1);
  if (state === "IDLE") {
    btnDepart.disabled = false; btnNextSeg.style.display = "none"; btnSkipSoon.disabled = true; btnIdleAnn.style.display = "inline-block";
  } else if (state === "RUNNING") {
    btnDepart.disabled = true; btnNextSeg.style.display = "none"; btnSkipSoon.disabled = false; btnIdleAnn.style.display = "none";
  } else {
    btnDepart.disabled = true; btnNextSeg.style.display = (segIdx < DATA.segments.length - 1) ? "inline-block" : "none"; btnSkipSoon.disabled = true; btnIdleAnn.style.display = "none";
  }
}

function setViewPage(page, keepDoorTimers) {
  if (!keepDoorTimers) clearDoorTimers();
  viewPage = page;
  pageHoldSec = 0;
  elPageRoute.style.display = (page === "ROUTE") ? "flex" : "none";
  elPageTransfer.style.display = (page === "TRANSFER") ? "flex" : "none";
  elPageDoor.style.display = (page === "DOOR") ? "flex" : "none";
  elPageManner.style.display = (page === "MANNER") ? "flex" : "none";
  if (page === "TRANSFER") transferShownInSeg = true;
}

function playArrivalDoorOnce(seg) {
  clearDoorTimers();
  renderDoorPage(seg, false);
  setViewPage("DOOR", true);

  doorOpenTimeout = setTimeout(() => {
    if (viewPage === "DOOR") renderDoorPage(seg, true);
  }, 400);

  doorReturnTimeout = setTimeout(() => {
    if (viewPage === "DOOR") setViewPage("ROUTE");
  }, 4200);
}

/* ===== チャイム再生（AudioContextを確実にawait resume） ===== */
async function playChime(shortMode, gen) {
  if (gen !== runGeneration) return;
  try {
    if (!audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) audioCtx = new AC();
    }
    if (!audioCtx) return;
    if (audioCtx.state === "suspended") {
      await audioCtx.resume().catch(() => {});
    }
    if (gen !== runGeneration || audioCtx.state !== "running") return;

    const now = audioCtx.currentTime;
    const notes = shortMode
      ? [{ freq: 783.99, start: 0.0, dur: 0.20 }, { freq: 659.25, start: 0.18, dur: 0.30 }]
      : [{ freq: 783.99, start: 0.0, dur: 0.35 }, { freq: 659.25, start: 0.32, dur: 0.55 }];
    notes.forEach(n => {
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(n.freq, now + n.start);
      gain.gain.setValueAtTime(0.001, now + n.start);
      gain.gain.exponentialRampToValueAtTime(0.20, now + n.start + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.001, now + n.start + n.dur);
      osc.connect(gain); gain.connect(audioCtx.destination);
      osc.start(now + n.start); osc.stop(now + n.start + n.dur + 0.05);
    });
    await new Promise(r => setTimeout(r, shortMode ? 520 : 950));
  } catch (e) {}
}

/* ===== Base64 MP3 再生（Web Audio API優先・スマホブロック完全回避） ===== */
function base64ToArrayBuffer(b64) {
  const binary = atob(b64);
  const len = binary.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) bytes[i] = binary.charCodeAt(i);
  return bytes.buffer;
}

function getCacheKey(b64) {
  return b64.length + ":" + b64.slice(0, 28) + ":" + b64.slice(-28);
}

async function decodeB64AudioBuffer(b64) {
  if (!b64) return null;
  const key = getCacheKey(b64);
  if (decodedBufferCache.has(key)) return decodedBufferCache.get(key);
  try {
    if (!audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) audioCtx = new AC();
    }
    if (!audioCtx) return null;
    const arrBuf = base64ToArrayBuffer(b64);
    const decoded = await new Promise((resolve, reject) => {
      const res = audioCtx.decodeAudioData(arrBuf, resolve, reject);
      if (res && typeof res.then === "function") res.then(resolve).catch(reject);
    });
    decodedBufferCache.set(key, decoded);
    return decoded;
  } catch (e) {
    return null;
  }
}

async function playBase64Audio(b64, gen) {
  if (!b64 || gen !== runGeneration) return true;

  // 1) 最優先：アンロック済み AudioContext で再生（タイマー発火でもスマホで確実に鳴る）
  try {
    if (!audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) audioCtx = new AC();
    }
    if (audioCtx) {
      if (audioCtx.state === "suspended") {
        await audioCtx.resume().catch(() => {});
      }
      if (gen !== runGeneration) return true;
      if (audioCtx.state === "running") {
        const buf = await decodeB64AudioBuffer(b64);
        if (gen !== runGeneration) return true;
        if (buf) {
          return await new Promise((resolve) => {
            const src = audioCtx.createBufferSource();
            src.buffer = buf;
            src.connect(audioCtx.destination);
            currentSourceNode = src;
            let settled = false;
            const finish = () => {
              if (settled) return;
              settled = true;
              if (currentSourceNode === src) currentSourceNode = null;
              clearTimeout(safety);
              resolve(true);
            };
            const safety = setTimeout(finish, Math.ceil(buf.duration * 1000) + 1500);
            src.onended = finish;
            try {
              src.start(0);
            } catch (e) {
              clearTimeout(safety);
              resolve(false);
            }
          });
        }
      }
    }
  } catch (e) {}

  // 2) フォールバック：アンロック済み単一 sharedAudio 要素を再利用して再生
  if (gen !== runGeneration) return true;
  return await new Promise((resolve) => {
    let settled = false;
    const done = (ok) => {
      if (settled) return;
      settled = true;
      sharedAudio.onended = null;
      sharedAudio.onerror = null;
      clearTimeout(safety);
      resolve(ok);
    };
    const safety = setTimeout(() => done(true), 25000);
    sharedAudio.muted = false;
    sharedAudio.onended = () => done(true);
    sharedAudio.onerror = () => done(false);
    sharedAudio.src = "data:audio/mp3;base64," + b64;
    sharedAudio.currentTime = 0;
    const p = sharedAudio.play();
    if (p && typeof p.catch === "function") p.catch(() => done(false));
  });
}

function speakWebSpeech(text, lang, rate, gen) {
  return new Promise((resolve) => {
    if (!text || !("speechSynthesis" in window) || gen !== runGeneration) { resolve(true); return; }
    let settled = false;
    const estMs = Math.max(4000, estimateClipSec(text, lang !== "ja-JP", rate || 1.0) * 1800 + 3500);
    const done = (ok) => {
      if (settled) return;
      settled = true;
      clearTimeout(safety);
      resolve(ok);
    };
    const safety = setTimeout(() => done(true), estMs);
    setTimeout(() => {
      if (gen !== runGeneration) { done(true); return; }
      try {
        const uttr = new SpeechSynthesisUtterance(text);
        uttr.lang = lang;
        uttr.rate = rate || (lang === "ja-JP" ? 1.05 : 1.0);
        uttr.onend = () => done(true);
        uttr.onerror = (ev) => done(!(ev && (ev.error === "not-allowed" || ev.error === "service-not-allowed")));
        window.speechSynthesis.speak(uttr);
      } catch (e) {
        done(false);
      }
    }, 60);
  });
}

function estimateClipSec(text, isEn, rateScale) {
  if (!text) return 0;
  return text.length / ((isEn ? 13.0 : 5.8) * (rateScale || 1.0));
}

async function getClipDuration(b64, text, isEn, rateScale) {
  if (!text) return 0;
  if (DATA.useEdge && b64 && audioCtx) {
    const buf = await decodeB64AudioBuffer(b64);
    if (buf && isFinite(buf.duration) && buf.duration > 0) return buf.duration;
  }
  return estimateClipSec(text, isEn, rateScale);
}

async function getPairDuration(seg, jpKey, enKey, jpText, enText, rateScale) {
  if (!jpText && !enText) return 0;
  const d1 = await getClipDuration(seg.audio ? seg.audio[jpKey] : "", jpText, false, rateScale);
  const d2 = await getClipDuration(seg.audio ? seg.audio[enKey] : "", enText, true, rateScale);
  return d1 + d2 + 0.3;
}

function getCurrentDoorVoice() {
  const key = (doorSide === "LEFT") ? "left" : "right";
  return { sc: DATA.doorScripts[key], au: DATA.doorAudio ? DATA.doorAudio[key] : null };
}

/* ===== 音声再生群 ===== */
async function runIdleAnnouncement(seg) {
  if (state !== "IDLE" || isSpeaking || !seg || !seg.idleScripts) return;
  const gen = runGeneration;
  isSpeaking = true;
  setAudioLamp(true, "🔊 停車中案内");

  const sc = seg.idleScripts;
  const useEdgeHere = DATA.useEdge && seg.idleAudio && seg.idleAudio.jp;
  elSubtitle.textContent = "【停車中案内】" + sc.jp_disp + " / " + sc.en_disp;

  await playChime(true, gen);
  if (gen !== runGeneration || state !== "IDLE") return;

  let ok1 = true, ok2 = true;
  if (useEdgeHere) {
    ok1 = await playBase64Audio(seg.idleAudio.jp, gen);
    if (gen !== runGeneration || state !== "IDLE") return;
    if (ok1) ok2 = await playBase64Audio(seg.idleAudio.en, gen);
  } else {
    ok1 = await speakWebSpeech(sc.jp, "ja-JP", 1.04, gen);
    if (gen !== runGeneration || state !== "IDLE") return;
    if (ok1) ok2 = await speakWebSpeech(sc.en_speech, "en-US", 1.0, gen);
  }

  if (gen === runGeneration) {
    isSpeaking = false;
    setAudioLamp(false, audioUnlocked ? "🔈 待機中" : "🔇 未解除");
    if (!ok1 || !ok2) {
      elSubtitle.textContent = "⚠️ 自動再生制限で保留されました。「🔊 停車中アナウンス」を押すと音声が鳴り始めます。";
    }
  }
}

function startIdleAnnouncementLoop(triggerImmediately) {
  stopIdleAnnouncementLoop();
  const seg = DATA.segments[segIdx];
  if (!seg || state !== "IDLE" || segIdx !== 0 || !chkIdleAnnounce.checked) {
    if (seg && state === "IDLE") elScheduleInfo.textContent = seg.from + "駅に停車中（「発車する」で計測開始）";
    return;
  }

  nextIdleAt = Date.now() + IDLE_ANNOUNCE_MS;
  if (triggerImmediately && audioUnlocked) runIdleAnnouncement(seg);

  idleIntervalId = setInterval(() => {
    if (state !== "IDLE" || segIdx !== 0 || !chkIdleAnnounce.checked) { stopIdleAnnouncementLoop(); return; }
    nextIdleAt = Date.now() + IDLE_ANNOUNCE_MS;
    if (audioUnlocked) runIdleAnnouncement(DATA.segments[segIdx]);
  }, IDLE_ANNOUNCE_MS);

  const updateIdleMsg = () => {
    if (state !== "IDLE" || segIdx !== 0 || !chkIdleAnnounce.checked) return;
    if (!audioUnlocked) {
      elScheduleInfo.textContent = "🚉 始発停車中（ボタンをタップすると音声が有効になります）";
      return;
    }
    const remSec = Math.max(1, Math.ceil((nextIdleAt - Date.now()) / 1000));
    elScheduleInfo.textContent = "🚉 始発停車中（次回1分おき案内まで約 " + remSec + "秒）";
  };
  updateIdleMsg();
  idleCountdownId = setInterval(updateIdleMsg, 1000);
}

async function runDepartureAnnouncement(seg, plan) {
  if (isSpeaking) return;
  const gen = runGeneration;
  isSpeaking = true;
  setAudioLamp(true, "🔊 発車案内中");

  const sc = seg.scripts;
  const useEdgeHere = DATA.useEdge && seg.audio;
  const jpSubs = [], enSubs = [];
  if (plan.playGreetBasic) { jpSubs.push(sc.greet_basic_jp_disp); enSubs.push(sc.greet_basic_en_disp); }
  if (plan.playGreetStops) { jpSubs.push(sc.greet_stops_jp_disp); enSubs.push(sc.greet_stops_en_disp); }
  if (plan.playNext) { jpSubs.push(sc.next_jp_disp); enSubs.push(sc.next_en_disp); }
  elSubtitle.textContent = jpSubs.join(" ") + " / " + enSubs.join(" ");

  await playChime(false, gen);
  if (gen !== runGeneration) return;

  if (plan.playGreetBasic) {
    if (useEdgeHere) await playBase64Audio(seg.audio.greet_basic_jp, gen);
    else await speakWebSpeech(sc.greet_basic_jp, "ja-JP", 1.04, gen);
    if (gen !== runGeneration) return;
  }
  if (plan.playGreetStops) {
    if (useEdgeHere) await playBase64Audio(seg.audio.greet_stops_jp, gen);
    else await speakWebSpeech(sc.greet_stops_jp, "ja-JP", 1.05, gen);
    if (gen !== runGeneration) return;
  }
  if (plan.playNext) {
    if (useEdgeHere) await playBase64Audio(seg.audio.next_jp, gen);
    else await speakWebSpeech(sc.next_jp, "ja-JP", 1.05, gen);
    if (gen !== runGeneration) return;
  }
  if (plan.playGreetBasic) {
    if (useEdgeHere) await playBase64Audio(seg.audio.greet_basic_en, gen);
    else await speakWebSpeech(sc.greet_basic_en_speech, "en-US", 1.0, gen);
    if (gen !== runGeneration) return;
  }
  if (plan.playGreetStops) {
    if (useEdgeHere) await playBase64Audio(seg.audio.greet_stops_en, gen);
    else await speakWebSpeech(sc.greet_stops_en_speech, "en-US", 1.0, gen);
    if (gen !== runGeneration) return;
  }
  if (plan.playNext) {
    if (useEdgeHere) await playBase64Audio(seg.audio.next_en, gen);
    else await speakWebSpeech(sc.next_en_speech, "en-US", 1.0, gen);
    if (gen !== runGeneration) return;
  }

  if (gen === runGeneration) { isSpeaking = false; setAudioLamp(false, "🔈 待機中"); }
}

async function runMannerAnnouncement(seg) {
  if (isSpeaking) return;
  const gen = runGeneration;
  isSpeaking = true;
  setAudioLamp(true, "🔊 マナー案内中");
  setViewPage("MANNER");

  const sc = seg.scripts;
  const useEdgeHere = DATA.useEdge && seg.audio;
  elSubtitle.textContent = "【車内マナー】" + sc.manner_jp + " / " + sc.manner_en_disp;

  await playChime(true, gen);
  if (gen !== runGeneration) return;

  if (useEdgeHere) {
    await playBase64Audio(seg.audio.manner_jp, gen);
    if (gen !== runGeneration) return;
    await playBase64Audio(seg.audio.manner_en, gen);
  } else {
    await speakWebSpeech(sc.manner_jp, "ja-JP", 1.02, gen);
    if (gen !== runGeneration) return;
    await speakWebSpeech(sc.manner_en_speech, "en-US", 1.0, gen);
  }

  if (gen === runGeneration) {
    isSpeaking = false;
    setAudioLamp(false, "🔈 待機中");
    if (viewPage === "MANNER") setViewPage("ROUTE");
  }
}

async function runSoonAnnouncement(type, seg) {
  if (isSpeaking) return;
  const gen = runGeneration;
  isSpeaking = true;
  setAudioLamp(true, type === "SOON_MIN" ? "🔊 短縮放送中" : "🔊 まもなく放送");

  const sp = seg.soonParts;
  const { sc: dSc, au: dAu } = getCurrentDoorVoice();
  const useEdgeHere = DATA.useEdge && seg.audio;
  const isMin = (type === "SOON_MIN");

  const headJpDisp = isMin ? sp.min_head_jp_disp : sp.head_jp_disp;
  const tailJpDisp = isMin ? sp.min_tail_jp_disp : sp.tail_jp_disp;
  const headEnDisp = isMin ? sp.min_head_en_disp : sp.head_en_disp;
  const tailEnDisp = isMin ? sp.min_tail_en_disp : sp.tail_en_disp;

  const fullJpSub = [headJpDisp, dSc.jp_disp, tailJpDisp].filter(Boolean).join(" ");
  const fullEnSub = [headEnDisp, dSc.en_disp, tailEnDisp].filter(Boolean).join(" ");
  elSubtitle.textContent = (isMin ? "【短縮案内】" : "") + fullJpSub + " / " + fullEnSub;

  await playChime(isMin, gen);
  if (gen !== runGeneration) return;

  const rateJp = isMin ? 1.15 : 1.05;
  const rateEn = isMin ? 1.08 : 1.0;

  const jpSteps = isMin
    ? [
        [seg.audio ? seg.audio.soon_min_head_jp : "", sp.min_head_jp],
        [dAu ? dAu.jp : "", dSc.jp],
        [seg.audio ? seg.audio.soon_min_tail_jp : "", sp.min_tail_jp],
      ]
    : [
        [seg.audio ? seg.audio.soon_head_jp : "", sp.head_jp],
        [dAu ? dAu.jp : "", dSc.jp],
        [seg.audio ? seg.audio.soon_tail_jp : "", sp.tail_jp],
      ];

  for (const [b64, txt] of jpSteps) {
    if (!txt) continue;
    if (useEdgeHere && b64) await playBase64Audio(b64, gen);
    else await speakWebSpeech(txt, "ja-JP", rateJp, gen);
    if (gen !== runGeneration) return;
  }

  const enSteps = isMin
    ? [
        [seg.audio ? seg.audio.soon_min_head_en : "", sp.min_head_en_speech],
        [dAu ? dAu.en : "", dSc.en_speech],
        [seg.audio ? seg.audio.soon_min_tail_en : "", sp.min_tail_en_speech],
      ]
    : [
        [seg.audio ? seg.audio.soon_head_en : "", sp.head_en_speech],
        [dAu ? dAu.en : "", dSc.en_speech],
        [seg.audio ? seg.audio.soon_tail_en : "", sp.tail_en_speech],
      ];

  for (const [b64, txt] of enSteps) {
    if (!txt) continue;
    if (useEdgeHere && b64) await playBase64Audio(b64, gen);
    else await speakWebSpeech(txt, "en-US", rateEn, gen);
    if (gen !== runGeneration) return;
  }

  if (gen === runGeneration) { isSpeaking = false; setAudioLamp(false, "🔈 待機中"); }
}

/* ===== トレインビジョン画面描画 ===== */
function getMainStationClass(text, isEn) {
  const len = text.length;
  if (isEn) {
    if (len >= 18) return "xs";
    if (len >= 13) return "sm";
    if (len >= 9) return "md";
    return "";
  }
  if (len === 2) return "short2";
  if (len === 3) return "short3";
  if (len >= 9) return "xs";
  if (len >= 7) return "sm";
  if (len >= 5) return "md";
  return "";
}

function updateHeaderDisplay(seg, isSoonMode) {
  const isEn = (langIdx === 2);
  const isIdle = (state === "IDLE");

  document.documentElement.style.setProperty("--line-color", seg.lineColor);
  document.documentElement.style.setProperty("--type-color", seg.trainTypeColor);

  elTypeBadge.textContent = isEn ? seg.trainTypeEn : seg.trainTypeJp;
  elTypeBadge.className = "type-badge" + (isEn ? " en-mode" : "");

  if (seg.throughLine) {
    elTopThrough.style.display = "inline-block";
    elTopThrough.textContent = isEn ? ("Via " + seg.throughLineEn) : (seg.throughLine + "直通");
  } else {
    elTopThrough.style.display = "inline-block";
    elTopThrough.textContent = isEn ? seg.lineEn : seg.lineNameShort;
  }

  if (isEn) {
    elTopDestName.textContent = "For " + DATA.terminalEn;
    elTopDestSuffix.textContent = "";
    elCarUnit.textContent = "Car";
  } else {
    elTopDestName.textContent = DATA.terminalJp;
    elTopDestSuffix.textContent = "ゆき";
    elCarUnit.textContent = "号車";
  }
  elTopDestName.className = "top-dest-name";
  const dLen = elTopDestName.textContent.length;
  if (dLen >= 14) elTopDestName.classList.add("sm");
  else if (dLen >= 8) elTopDestName.classList.add("md");

  let stStr = "";
  if (isIdle) stStr = isEn ? "Stopping at" : "ただいま";
  else if (state === "ARRIVED") stStr = isEn ? "Now stopping" : "ただいま";
  else if (isSoonMode) stStr = isEn ? "Arriving at" : "まもなく";
  else stStr = isEn ? "Next" : (langIdx === 1 ? "つぎは" : "次は");

  elStatusText.textContent = stStr;
  elStatusText.className = "tv-status-text" + (isEn ? " en" : "");

  const dispName = isIdle ? seg.from : seg.to;
  const dispKana = isIdle ? seg.fromKana : seg.toKana;
  const dispEn = isIdle ? seg.fromEn : seg.toEn;
  elHeaderNumPrefix.textContent = isIdle ? seg.fromNumPrefix : seg.toNumPrefix;
  elHeaderNumVal.textContent = isIdle ? seg.fromNumVal : seg.toNumVal;

  const targetText = langIdx === 0 ? dispName : (langIdx === 1 ? dispKana : dispEn);
  const szCls = getMainStationClass(targetText, isEn);

  elStationMain.classList.add("fade");
  setTimeout(() => {
    elStationMain.textContent = targetText;
    elStationMain.className = "tv-station-name " + szCls;
  }, 110);

  elRouteFootnote.innerHTML = isEn
    ? "Times may vary depending<br>on operating conditions."
    : "運転状況により、<br>多少時間は異なります。";
}

function renderDoorPage(seg, isOpenNow) {
  if (!seg) return;
  const isIdle = (state === "IDLE");
  const openFlag = (typeof isOpenNow === "boolean") ? isOpenNow : (state === "ARRIVED");
  const staName = isIdle ? seg.from : seg.to;
  const staEn = isIdle ? seg.fromEn : seg.toEn;
  const staCode = isIdle ? (seg.fromNumPrefix + "-" + seg.fromNumVal) : (seg.toNumPrefix + "-" + seg.toNumVal);

  elDoorBanner.textContent = staName + "駅 ドアのご案内 / Door Information";
  elDoorPlatCode.textContent = staCode;
  elDoorPlatName.textContent = staName;
  elDoorPlatEn.textContent = staEn;

  const isThisSide = (doorSide === "LEFT");
  elDoorSidePill.className = "door-side-pill" + (isThisSide ? "" : " opposite");

  if (isThisSide) {
    elDoorSidePill.textContent = openFlag ? "◀ こちら側（左側）が開きます" : "◀ まもなく左側が開きます";
    elDoorMsgJp.innerHTML = "こちら側（左側）のドアが<br>開きます";
    elDoorMsgEn.textContent = "The doors on the left side will open.";
  } else {
    elDoorSidePill.textContent = openFlag ? "▶ 反対側（右側）が開きます" : "▶ まもなく右側が開きます";
    elDoorMsgJp.innerHTML = "反対側（右側）のドアが<br>開きます";
    elDoorMsgEn.textContent = "The doors on the right side will open.";
  }

  elDoorCaution.textContent = "⚠️ 開くドアと足元にご注意ください / Please watch the opening doors and your step.";
  elDoorFrameOuter.className = "door-frame-outer " + (openFlag ? "active-open" : "pre-open");
}

function renderTransferPage(seg) {
  const isIdle = (state === "IDLE");
  const staName = isIdle ? seg.from : seg.to;
  const transfers = isIdle ? seg.fromTransfers : seg.transfers;
  const facility = isIdle ? seg.fromFacility : seg.facility;
  const throughNote = isIdle ? "" : seg.throughNote;

  elTransferBanner.textContent = staName + "駅 のりかえ / Transfer";
  if (throughNote) { elTvThroughNotice.style.display = "block"; elTvThroughNotice.textContent = "🔄 " + throughNote; }
  else { elTvThroughNotice.style.display = "none"; }

  elTransferGrid.innerHTML = "";
  const cnt = transfers ? transfers.length : 0;
  let gridCls = "transfer-grid ";
  if (cnt <= 1) gridCls += "cols-1";
  else if (cnt === 2 || cnt === 4) gridCls += "cols-2";
  else if (cnt === 3) gridCls += "cols-3";
  else if (cnt <= 6) gridCls += "cols-3 compact";
  else gridCls += "cols-4 compact";
  elTransferGrid.className = gridCls;

  if (cnt === 0) {
    elTransferGrid.innerHTML = '<div style="font-size:20px; font-weight:700; color:#64748B;">この駅の乗換路線はありません / No transfer lines</div>';
  } else {
    transfers.forEach(tr => {
      const card = document.createElement("div");
      card.className = "tv-tr-card";
      card.innerHTML =
        '<div class="tv-tr-icon" style="background:' + tr.color + ';">' + tr.numPrefix + '</div>' +
        '<div>' +
          '<div class="tv-tr-text-jp">' + tr.name + (tr.walk_note ? '<span class="tv-tr-walk">' + tr.walk_note + '</span>' : '') + '</div>' +
          '<div class="tv-tr-text-en">' + tr.en + '</div>' +
        '</div>';
      elTransferGrid.appendChild(card);
    });
  }

  if (facility) {
    elTvFacilityBanner.style.display = "block";
    elTvFacilityBanner.textContent = "📍 最寄り施設：" + facility;
    elRouteFacilityNote.style.display = "block";
    elRouteFacilityNote.textContent = "📍 " + staName + "駅：" + facility;
  } else {
    elTvFacilityBanner.style.display = "none";
    elRouteFacilityNote.style.display = "none";
  }
}

function getVertClass(name) {
  const n = name.length;
  if (n === 2) return "len2";
  if (n === 3) return "len3";
  if (n >= 7) return "len7";
  if (n === 6) return "len6";
  if (n === 5) return "len5";
  return "";
}

function renderRoutePage(seg, elapsedSec) {
  const isEn = (langIdx === 2);
  const allStas = DATA.routeStations || [];
  const totalStas = allStas.length;
  if (totalStas === 0) return;

  const hasSkip = allStas.some(s => s.isSkip);
  const windowSize = Math.min(hasSkip ? 6 : 5, totalStas);
  elPageRoute.classList.toggle("dense-cols", windowSize >= 6);

  const fromR = seg.fromRouteIdx;
  const toR = seg.toRouteIdx;
  const segStartCum = allStas[fromR].cumSecFromStart;
  const currentTotalElapsed = (state === "IDLE")
    ? segStartCum
    : (state === "ARRIVED" ? allStas[toR].cumSecFromStart : segStartCum + elapsedSec);

  let passedIdx = fromR;
  if (state === "IDLE") {
    passedIdx = fromR - 1;
  } else if (state === "ARRIVED") {
    passedIdx = toR - 1;
  } else {
    for (let k = fromR; k < toR; k++) {
      if (allStas[k].cumSecFromStart <= currentTotalElapsed) {
        passedIdx = k;
      }
    }
  }

  const anchorIdx = (state === "IDLE") ? fromR : (state === "ARRIVED" ? toR : passedIdx);
  const winStart = Math.max(0, Math.min(anchorIdx, totalStas - windowSize));
  const winEnd = winStart + windowSize - 1;

  const orderedCols = [];
  for (let rIdx = winEnd; rIdx >= winStart; rIdx--) {
    const st = allStas[rIdx];
    const isCurrentStop = (state === "IDLE" && rIdx === fromR) || (state === "ARRIVED" && rIdx === toR);
    const isPassed = (state === "IDLE")
      ? (rIdx < fromR)
      : (state === "ARRIVED" ? (rIdx < toR) : (rIdx <= passedIdx));
    const isNextStop = (state === "RUNNING" && rIdx === toR);
    const isAheadBoundary = (state === "RUNNING" && rIdx === passedIdx + 1);
    const remSec = Math.max(0, st.cumSecFromStart - currentTotalElapsed);

    let leftBarColor = st.nextEdgeColor || st.lineColor;
    if (state === "IDLE") {
      if (rIdx < fromR) leftBarColor = GRAY_BAR;
    } else if (state === "ARRIVED") {
      if (rIdx < toR) leftBarColor = GRAY_BAR;
    } else {
      if (rIdx <= passedIdx) leftBarColor = GRAY_BAR;
    }

    let rightBarColor = st.prevEdgeColor || "#CBD5E1";
    if (rIdx === 0) {
      rightBarColor = isPassed ? GRAY_BAR : "#CBD5E1";
    } else if (state === "IDLE") {
      if (rIdx <= fromR) rightBarColor = GRAY_BAR;
    } else if (state === "ARRIVED") {
      if (rIdx <= toR) rightBarColor = GRAY_BAR;
    } else {
      if (rIdx <= passedIdx) rightBarColor = GRAY_BAR;
    }

    orderedCols.push({
      rIdx,
      name: st.name,
      en: st.en,
      code: st.code,
      isSkip: Boolean(st.isSkip),
      leftBarColor,
      rightBarColor,
      isPassed,
      isCurrentStop,
      isNextStop,
      isAheadBoundary,
      isTerminalStation: (rIdx === totalStas - 1),
      remSec,
      transfers: st.isSkip ? [] : (st.transfers || []),
      isSwitchPoint: Boolean(st.switchToLineName && rIdx > fromR),
      switchLabel: st.switchToLineName || "",
      switchColor: st.switchToLineColor || st.lineColor,
    });
  }

  const colCount = orderedCols.length;
  elNamesRow.style.setProperty("--sta-cols", colCount);
  elBarRow.style.setProperty("--sta-cols", colCount);
  elMiniTrRow.style.setProperty("--sta-cols", colCount);
  document.documentElement.style.setProperty("--tip-color", orderedCols[0] ? orderedCols[0].leftBarColor : seg.lineColor);

  elNamesRow.innerHTML = "";
  const leftLineDiv = document.createElement("div");
  leftLineDiv.className = "left-line-label";
  leftLineDiv.textContent = isEn ? seg.lineEn : seg.lineNameShort;
  elNamesRow.appendChild(leftLineDiv);

  orderedCols.forEach(c => {
    const cell = document.createElement("div");
    cell.className = "sta-head-cell";
    const statusCls = (c.isSkip ? " skip-sta" : "") + (c.isPassed ? " passed" : "");
    const vertNameHtml = c.name.replace(/ー/g, '<span class="vert-bar">ー</span>');
    cell.innerHTML = isEn
      ? '<div class="sta-en-slant-wrap"><div class="sta-en-slant' + (c.en.length >= 13 ? " sm" : "") + statusCls + '">' + c.en + '</div></div><div class="sta-mini-code' + statusCls + '">' + c.code + '</div>'
      : '<div class="sta-vert-name ' + getVertClass(c.name) + statusCls + '">' + vertNameHtml + '</div><div class="sta-mini-code' + statusCls + '">' + c.code + '</div>';
    elNamesRow.appendChild(cell);
  });

  elBarRow.innerHTML = "";
  const unitCell = document.createElement("div");
  unitCell.className = "bar-unit-cell";
  unitCell.innerHTML = '<div class="bar-arrow-tip">' + (isEn ? "(min.)" : "(分)") + '</div>';
  elBarRow.appendChild(unitCell);

  orderedCols.forEach(c => {
    const cell = document.createElement("div");
    cell.className = "bar-sta-cell";

    let markerHtml = "";
    if (c.isSkip) {
      markerHtml = '<div class="bar-skip-mark">' + getSkipMarkSvg(c.isPassed) + '</div>';
    } else if (c.isCurrentStop) {
      markerHtml = '<div class="bar-here-dot"></div>';
    } else if (c.isPassed) {
      markerHtml = '<div class="bar-passed-dot"></div>';
    } else {
      const mStr = formatMinutesCeil(c.remSec);
      markerHtml = '<div class="bar-eta-box' + (c.isNextStop ? " next-stop" : "") + '">' + mStr + '</div>';
    }

    let chevHtml = "";
    if (c.isAheadBoundary) {
      chevHtml = '<div class="train-pos-chevron">' + RED_CHEVRON_SVG + '</div>';
    } else if (c.isCurrentStop && !c.isTerminalStation) {
      chevHtml = '<div class="train-pos-chevron at-stop">' + RED_CHEVRON_SVG + '</div>';
    }

    cell.innerHTML =
      '<div class="bar-half-left" style="background:' + c.leftBarColor + ';"></div>' +
      '<div class="bar-half-right" style="background:' + c.rightBarColor + ';"></div>' +
      markerHtml + chevHtml;
    elBarRow.appendChild(cell);
  });

  elMiniTrRow.innerHTML = "<div></div>";
  orderedCols.forEach(c => {
    const cell = document.createElement("div");
    cell.className = "mini-tr-cell";
    if (!c.isSkip) {
      if (c.isSwitchPoint) {
        const sw = document.createElement("div");
        sw.className = "switch-chip";
        sw.style.background = c.switchColor;
        sw.textContent = "↳" + c.switchLabel;
        cell.appendChild(sw);
      }
      (c.transfers || []).slice(0, 3).forEach(tr => {
        const item = document.createElement("div");
        item.className = "mini-tr-item";
        item.innerHTML = '<span class="mini-tr-sq" style="background:' + tr.color + ';">' + tr.numPrefix + '</span><span class="mini-tr-name">' + (isEn ? tr.en : tr.name) + '</span>';
        cell.appendChild(item);
      });
    }
    elMiniTrRow.appendChild(cell);
  });
}

function renderSegmentStatic(seg) {
  const isIdle = (state === "IDLE");
  transferShownInSeg = false;
  const flag = seg.switchedFrom ? (" [" + seg.switchedFrom + "→" + seg.lineName + "]") : (seg.isTerminal ? " [終着駅]" : "");
  elSegMetric.textContent = isIdle
    ? ("停車中：" + seg.from + "（次駅 " + seg.to + " / " + seg.duration + "秒）" + flag)
    : (seg.from + " → " + seg.to + "（" + seg.duration + "秒）" + flag);
  elRemMetric.textContent = isIdle ? "出発待ち" : ("到着まで " + seg.duration + "秒");
  elProgress.style.width = "0%";

  updateHeaderDisplay(seg, false);
  renderRoutePage(seg, 0);
  renderTransferPage(seg);
  renderDoorPage(seg, false);
  setViewPage("ROUTE");
  updateControlButtons();
  fitLcdToViewport();
}

async function buildSegmentPlan(seg) {
  const sc = seg.scripts;
  const sp = seg.soonParts;
  const { sc: dSc, au: dAu } = getCurrentDoorVoice();

  const greetBasicDur = await getPairDuration(seg, "greet_basic_jp", "greet_basic_en", sc.greet_basic_jp, sc.greet_basic_en_speech, 1.0);
  const greetStopsDur = await getPairDuration(seg, "greet_stops_jp", "greet_stops_en", sc.greet_stops_jp, sc.greet_stops_en_speech, 1.0);
  const mannerDur = (sc.manner_jp ? 0.6 : 0) + await getPairDuration(seg, "manner_jp", "manner_en", sc.manner_jp, sc.manner_en_speech, 1.0);
  const nextDur = await getPairDuration(seg, "next_jp", "next_en", sc.next_jp, sc.next_en_speech, 1.02);

  const doorJpDur = await getClipDuration(dAu ? dAu.jp : "", dSc.jp, false, 1.05);
  const doorEnDur = await getClipDuration(dAu ? dAu.en : "", dSc.en_speech, true, 1.0);
  const doorPairDur = doorJpDur + doorEnDur;

  const fullSoonDur = 1.0
    + await getClipDuration(seg.audio ? seg.audio.soon_head_jp : "", sp.head_jp, false, 1.02)
    + await getClipDuration(seg.audio ? seg.audio.soon_tail_jp : "", sp.tail_jp, false, 1.02)
    + await getClipDuration(seg.audio ? seg.audio.soon_head_en : "", sp.head_en_speech, true, 1.02)
    + await getClipDuration(seg.audio ? seg.audio.soon_tail_en : "", sp.tail_en_speech, true, 1.02)
    + doorPairDur + 0.35;

  const minSoonDur = 0.6
    + await getClipDuration(seg.audio ? seg.audio.soon_min_head_jp : "", sp.min_head_jp, false, 1.12)
    + await getClipDuration(seg.audio ? seg.audio.soon_min_tail_jp : "", sp.min_tail_jp, false, 1.12)
    + await getClipDuration(seg.audio ? seg.audio.soon_min_head_en : "", sp.min_head_en_speech, true, 1.12)
    + await getClipDuration(seg.audio ? seg.audio.soon_min_tail_en : "", sp.min_tail_en_speech, true, 1.12)
    + doorPairDur + 0.3;

  const maxAllowedSoon = seg.duration - DATA.targetFinishBefore - 0.6;
  const useMinimalSoon = (fullSoonDur > maxAllowedSoon);
  const chosenSoonType = useMinimalSoon ? "SOON_MIN" : "SOON";
  const chosenSoonDur = useMinimalSoon ? minSoonDur : fullSoonDur;

  const soonTriggerRemaining = DATA.targetFinishBefore + chosenSoonDur;
  const soonStartElapsed = Math.max(0.5, seg.duration - soonTriggerRemaining);
  const depStartElapsed = 1.0;
  const depWindow = soonStartElapsed - depStartElapsed - 2.0;
  const chimeCost = 1.0;

  let playNext = (seg.duration > DATA.shortThreshold) && (chimeCost + nextDur <= depWindow);
  let playGreetBasic = false;
  let playGreetStops = false;

  if (playNext && sc.greet_basic_jp) {
    const needWithBasic = chimeCost + greetBasicDur + nextDur;
    if (needWithBasic <= depWindow) {
      playGreetBasic = true;
      if (sc.greet_stops_jp && (needWithBasic + greetStopsDur <= depWindow)) playGreetStops = true;
    }
  }

  const hasDepartureBlock = playNext;
  const depTotalDur = hasDepartureBlock
    ? chimeCost + (playGreetBasic ? greetBasicDur : 0) + (playGreetStops ? greetStopsDur : 0) + nextDur
    : 0;

  let playManner = false;
  let mannerTriggerElapsed = -1;
  if (sc.manner_jp) {
    const depEndElapsed = hasDepartureBlock ? (depStartElapsed + depTotalDur) : 1.0;
    const midGap = soonStartElapsed - depEndElapsed;
    if (midGap >= mannerDur + 8.0) {
      playManner = true;
      mannerTriggerElapsed = depEndElapsed + Math.max(4.0, (midGap - mannerDur) / 2.0);
    }
  }

  return {
    chosenSoonType, chosenSoonDur, fullSoonDur, soonTriggerRemaining,
    depStartElapsed, hasDepartureBlock, playGreetBasic, playGreetStops,
    playNext, playManner, mannerTriggerElapsed,
  };
}

async function startSegmentRun() {
  unlockAudioSync();
  const seg = DATA.segments[segIdx];
  if (!seg) return;

  if (autoNextTimeout) clearTimeout(autoNextTimeout);
  clearDoorTimers();
  stopIdleAnnouncementLoop();
  stopAllAudio();

  state = "RUNNING";
  depPlayed = false;
  mannerPlayed = false;
  soonPlayed = false;
  startTime = Date.now();

  renderSegmentStatic(seg);

  const plan = await buildSegmentPlan(seg);
  currentPlan = plan;

  const badges = [];
  if (seg.switchedFrom) badges.push("🔄" + seg.lineName + "へ切替");
  if (plan.playGreetBasic) badges.push("ご挨拶＋行先");
  if (plan.playGreetStops) badges.push("停車駅");
  if (plan.playNext) badges.push("次は");
  if (plan.playManner) badges.push("マナー");
  badges.push(plan.chosenSoonType === "SOON_MIN" ? "⚡短縮まもなく(ドア案内付)" : "まもなく(ドア案内付)");
  elScheduleInfo.textContent = "放送：" + badges.join(" → ");

  const startInSoonMode = !plan.hasDepartureBlock;
  updateHeaderDisplay(seg, startInSoonMode);

  if (timerId) clearInterval(timerId);
  timerId = setInterval(() => {
    const elapsed = (Date.now() - startTime) / 1000;
    const remaining = Math.max(0, seg.duration - elapsed);
    const pct = Math.min(100, (elapsed / seg.duration) * 100);

    elRemMetric.textContent = "到着まで " + Math.ceil(remaining) + "秒";
    elProgress.style.width = pct.toFixed(1) + "%";
    if (viewPage === "ROUTE") renderRoutePage(seg, elapsed);

    if (plan.hasDepartureBlock && !depPlayed && elapsed >= plan.depStartElapsed) {
      depPlayed = true;
      runDepartureAnnouncement(seg, plan);
    }

    if (plan.playManner && !mannerPlayed && !isSpeaking && elapsed >= plan.mannerTriggerElapsed && remaining > plan.soonTriggerRemaining + 3.0) {
      mannerPlayed = true;
      runMannerAnnouncement(seg);
    }

    if (!soonPlayed && !isSpeaking) {
      if ((elapsed >= 0.5) && (remaining <= plan.soonTriggerRemaining)) {
        soonPlayed = true;
        updateHeaderDisplay(seg, true);
        const typeNow = (remaining < plan.fullSoonDur + 1.5) ? "SOON_MIN" : plan.chosenSoonType;
        runSoonAnnouncement(typeNow, seg);
      }
    }

    if (remaining <= 0) {
      clearInterval(timerId);
      state = "ARRIVED";
      elRemMetric.textContent = "到着・停車中";
      updateHeaderDisplay(seg, true);
      renderRoutePage(seg, seg.duration);
      updateControlButtons();

      if (chkAutoDoor.checked) playArrivalDoorOnce(seg);

      if (segIdx < DATA.segments.length - 1) {
        const nextSeg = DATA.segments[segIdx + 1];
        btnNextSeg.textContent = (nextSeg.lineName !== seg.lineName)
          ? ("▶ " + nextSeg.lineName + "へ直通発車")
          : "▶ 次の駅へ発車";
        elSubtitle.textContent = seg.to + " に到着しました。";
        if (chkAutoNext.checked) {
          autoNextTimeout = setTimeout(() => goToNextSegmentAndStart(), 8000);
        }
      } else {
        elSubtitle.textContent = "終点 " + seg.to + " に到着しました。本日もご利用ありがとうございました！";
      }
    }
  }, 250);
}

function goToNextSegmentAndStart() {
  unlockAudioSync();
  if (segIdx < DATA.segments.length - 1) {
    segIdx++;
    startSegmentRun();
  }
}

function jumpToSegment(newIdx) {
  unlockAudioSync();
  if (newIdx < 0 || newIdx >= DATA.segments.length) return;
  if (timerId) clearInterval(timerId);
  if (autoNextTimeout) clearTimeout(autoNextTimeout);
  clearDoorTimers();
  stopIdleAnnouncementLoop();
  stopAllAudio();

  segIdx = newIdx;
  state = "IDLE";
  depPlayed = false;
  mannerPlayed = false;
  soonPlayed = false;
  currentPlan = null;

  const seg = DATA.segments[segIdx];
  renderSegmentStatic(seg);
  if (segIdx === 0) {
    elSubtitle.textContent = "始発駅「" + seg.from + "」に停車中です。「発車する」で計測開始します。";
    startIdleAnnouncementLoop(true);
  } else {
    elSubtitle.textContent = seg.from + "駅（次駅：" + seg.to + "）へスキップしました。「発車する」で計測開始します。";
  }
}

function skipToSoonOrArrival() {
  unlockAudioSync();
  if (state !== "RUNNING" || !currentPlan) return;
  const seg = DATA.segments[segIdx];
  const elapsed = (Date.now() - startTime) / 1000;
  const remaining = seg.duration - elapsed;

  if (!soonPlayed && remaining > currentPlan.soonTriggerRemaining + 1.5) {
    stopAllAudio();
    depPlayed = true;
    mannerPlayed = true;
    const targetRem = Math.min(seg.duration - 0.8, currentPlan.soonTriggerRemaining + 0.6);
    startTime = Date.now() - (seg.duration - targetRem) * 1000;
    elSubtitle.textContent = "⏩ まもなく放送の直前へスキップしました。";
  } else if (remaining > 1.5) {
    stopAllAudio();
    soonPlayed = true;
    startTime = Date.now() - (seg.duration - 0.5) * 1000;
  }
}

btnDepart.addEventListener("click", startSegmentRun);
btnNextSeg.addEventListener("click", goToNextSegmentAndStart);
btnTogglePage.addEventListener("click", () => {
  unlockAudioSync();
  const order = ["ROUTE", "TRANSFER", "DOOR", "MANNER"];
  const next = order[(order.indexOf(viewPage) + 1) % order.length];
  setViewPage(next);
  if (next === "DOOR") {
    const seg = DATA.segments[segIdx];
    renderDoorPage(seg, false);
    doorOpenTimeout = setTimeout(() => { if (viewPage === "DOOR") renderDoorPage(seg, true); }, 350);
  }
});
btnDoorSide.addEventListener("click", () => {
  unlockAudioSync();
  doorSide = (doorSide === "LEFT") ? "RIGHT" : "LEFT";
  btnDoorSide.textContent = (doorSide === "LEFT") ? "🚪 開くドア：左側" : "🚪 開くドア：右側";
  btnDoorSide.style.background = (doorSide === "LEFT") ? "#B91C1C" : "#1D4ED8";
  if (viewPage === "DOOR") renderDoorPage(DATA.segments[segIdx], true);
});
btnIdleAnn.addEventListener("click", () => {
  unlockAudioSync();
  if (state !== "IDLE") return;
  stopAllAudio();
  if (segIdx === 0 && chkIdleAnnounce.checked) startIdleAnnouncementLoop(true);
  else runIdleAnnouncement(DATA.segments[segIdx]);
});
chkIdleAnnounce.addEventListener("change", () => {
  unlockAudioSync();
  if (state === "IDLE" && segIdx === 0) {
    if (chkIdleAnnounce.checked) startIdleAnnouncementLoop(true);
    else { stopIdleAnnouncementLoop(); stopAllAudio(); elScheduleInfo.textContent = "始発停車中（1分おき案内OFF）"; }
  }
});
btnSkipSoon.addEventListener("click", skipToSoonOrArrival);
btnPrevSeg.addEventListener("click", () => jumpToSegment(segIdx - 1));
btnSkipNext.addEventListener("click", () => jumpToSegment(segIdx + 1));
btnReset.addEventListener("click", () => jumpToSegment(0));

setInterval(() => {
  const seg = DATA.segments[segIdx];
  if (!seg) return;
  langIdx = (langIdx + 1) % 3;
  const isSoon = (seg.duration <= DATA.shortThreshold) || soonPlayed;
  updateHeaderDisplay(seg, isSoon);
  const elapsed = (state === "RUNNING") ? (Date.now() - startTime) / 1000 : (state === "ARRIVED" ? seg.duration : 0);
  if (viewPage === "ROUTE") renderRoutePage(seg, elapsed);
}, 3500);

setInterval(() => {
  if (!chkAutoPage.checked || viewPage === "MANNER" || viewPage === "DOOR") return;
  const seg = DATA.segments[segIdx];
  if (!seg) return;

  const trs = (state === "IDLE") ? seg.fromTransfers : seg.transfers;
  if (!trs || trs.length === 0) {
    if (viewPage !== "ROUTE") setViewPage("ROUTE");
    return;
  }

  pageHoldSec++;

  if (state === "RUNNING") {
    const elapsed = (Date.now() - startTime) / 1000;
    const remaining = Math.max(0, seg.duration - elapsed);
    if (seg.duration <= 35) {
      const startAt = Math.max(3, Math.floor(seg.duration * 0.28));
      const holdLimit = Math.min(5, Math.max(4, Math.floor(seg.duration * 0.28)));
      if (viewPage === "ROUTE" && !transferShownInSeg && elapsed >= startAt && remaining > 4) {
        setViewPage("TRANSFER");
      } else if (viewPage === "TRANSFER" && (pageHoldSec >= holdLimit || remaining <= 3)) {
        setViewPage("ROUTE");
      }
      return;
    }
    if (viewPage === "ROUTE" && !transferShownInSeg && remaining <= 12 && remaining >= 5) {
      setViewPage("TRANSFER");
      return;
    }
  }

  if (viewPage === "ROUTE" && pageHoldSec >= ROUTE_HOLD_SEC) setViewPage("TRANSFER");
  else if (viewPage === "TRANSFER" && pageHoldSec >= TRANSFER_HOLD_SEC) setViewPage("ROUTE");
}, 1000);

if (DATA.segments.length > 0) {
  renderSegmentStatic(DATA.segments[0]);
  startIdleAnnouncementLoop(false);
}
</script>
</body>
</html>
"""


def get_train_type_info(line_name: str) -> tuple[str, str, str]:
    if line_name == "桜町線(快速)":
        return "快速", "Rapid", "#D91E2A"
    if line_name == "中央新幹線":
        return "新幹線", "Shinkansen", "#B45309"
    return "各駅停車", "Local", "#143A96"


def get_short_line_name(line_name: str) -> str:
    return line_name.replace("(各停)", "").replace("(快速)", "")


def _split_first_sentence(text: str, sep: str) -> tuple[str, str]:
    if not text:
        return "", ""
    idx = text.find(sep)
    if idx == -1:
        return text.strip(), ""
    return text[: idx + 1].strip(), text[idx + 1 :].strip()


def build_soon_parts(scripts: dict) -> dict:
    h_jp, t_jp = _split_first_sentence(scripts["soon_jp"], "。")
    h_jp_d, t_jp_d = _split_first_sentence(scripts["soon_jp_disp"], "。")
    h_en, t_en = _split_first_sentence(scripts["soon_en_speech"], ".")
    h_en_d, t_en_d = _split_first_sentence(scripts["soon_en_disp"], ".")

    mh_jp, mt_jp = _split_first_sentence(scripts["soon_min_jp"], "。")
    mh_jp_d, mt_jp_d = _split_first_sentence(scripts["soon_min_jp_disp"], "。")
    mh_en, mt_en = _split_first_sentence(scripts["soon_min_en_speech"], ".")
    mh_en_d, mt_en_d = _split_first_sentence(scripts["soon_min_en_disp"], ".")

    return {
        "head_jp": h_jp, "tail_jp": t_jp,
        "head_jp_disp": h_jp_d, "tail_jp_disp": t_jp_d,
        "head_en_speech": h_en, "tail_en_speech": t_en,
        "head_en_disp": h_en_d, "tail_en_disp": t_en_d,
        "min_head_jp": mh_jp, "min_tail_jp": mt_jp,
        "min_head_jp_disp": mh_jp_d, "min_tail_jp_disp": mt_jp_d,
        "min_head_en_speech": mh_en, "min_tail_en_speech": mt_en,
        "min_head_en_disp": mh_en_d, "min_tail_en_disp": mt_en_d,
    }


def _compute_rapid_skipped_stops(u: str, v: str, rapid_sec: int, lines_data: dict) -> list[tuple[str, float]]:
    if u not in SAKURAMACHI_ALL_STATIONS or v not in SAKURAMACHI_ALL_STATIONS:
        return []
    iu, iv = SAKURAMACHI_ALL_STATIONS.index(u), SAKURAMACHI_ALL_STATIONS.index(v)
    if abs(iv - iu) <= 1:
        return []
    step = 1 if iv > iu else -1
    chain = [SAKURAMACHI_ALL_STATIONS[idx] for idx in range(iu, iv + step, step)]
    local_weights = [
        get_segment_time(lines_data, "桜町線(各停)", a, b)
        for a, b in zip(chain[:-1], chain[1:])
    ]
    local_total = sum(local_weights)
    if local_total <= 0:
        return []
    skipped = []
    cum = 0
    for idx in range(1, len(chain) - 1):
        cum += local_weights[idx - 1]
        offset_sec = round(rapid_sec * (cum / local_total), 2)
        skipped.append((chain[idx], offset_sec))
    return skipped


DOOR_SCRIPTS = {
    "left": {
        "jp": "お出口は、左側です。",
        "jp_disp": "お出口は左側です。",
        "en_speech": "The doors on the left side will open.",
        "en_disp": "The doors on the left side will open.",
    },
    "right": {
        "jp": "お出口は、右側です。",
        "jp_disp": "お出口は右側です。",
        "en_speech": "The doors on the right side will open.",
        "en_disp": "The doors on the right side will open.",
    },
}


async def _generate_door_audio_bundle() -> dict:
    lj, le, rj, re_ = await asyncio.gather(
        _synthesize_edge_tts_b64(DOOR_SCRIPTS["left"]["jp"], "ja-JP-NanamiNeural", "+5%"),
        _synthesize_edge_tts_b64(DOOR_SCRIPTS["left"]["en_speech"], "en-US-JennyNeural", "+0%"),
        _synthesize_edge_tts_b64(DOOR_SCRIPTS["right"]["jp"], "ja-JP-NanamiNeural", "+5%"),
        _synthesize_edge_tts_b64(DOOR_SCRIPTS["right"]["en_speech"], "en-US-JennyNeural", "+0%"),
    )
    return {"left": {"jp": lj, "en": le}, "right": {"jp": rj, "en": re_}}


@st.cache_data(show_spinner=False)
def get_cached_door_audio() -> dict:
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_generate_door_audio_bundle())
    finally:
        loop.close()


async def _generate_segment_audio_v2(scripts: dict, soon_parts: dict) -> dict:
    jp_voice = "ja-JP-NanamiNeural"
    en_voice = "en-US-JennyNeural"
    keys = [
        ("greet_basic_jp", scripts["greet_basic_jp"], jp_voice, "+3%"),
        ("greet_basic_en", scripts["greet_basic_en_speech"], en_voice, "+0%"),
        ("greet_stops_jp", scripts["greet_stops_jp"], jp_voice, "+5%"),
        ("greet_stops_en", scripts["greet_stops_en_speech"], en_voice, "+0%"),
        ("manner_jp", scripts["manner_jp"], jp_voice, "+2%"),
        ("manner_en", scripts["manner_en_speech"], en_voice, "+0%"),
        ("next_jp", scripts["next_jp"], jp_voice, "+5%"),
        ("next_en", scripts["next_en_speech"], en_voice, "+0%"),
        ("soon_head_jp", soon_parts["head_jp"], jp_voice, "+5%"),
        ("soon_tail_jp", soon_parts["tail_jp"], jp_voice, "+5%"),
        ("soon_head_en", soon_parts["head_en_speech"], en_voice, "+0%"),
        ("soon_tail_en", soon_parts["tail_en_speech"], en_voice, "+0%"),
        ("soon_min_head_jp", soon_parts["min_head_jp"], jp_voice, "+12%"),
        ("soon_min_tail_jp", soon_parts["min_tail_jp"], jp_voice, "+12%"),
        ("soon_min_head_en", soon_parts["min_head_en_speech"], en_voice, "+8%"),
        ("soon_min_tail_en", soon_parts["min_tail_en_speech"], en_voice, "+8%"),
    ]
    results = await asyncio.gather(*[
        _synthesize_edge_tts_b64(txt, voice, rate) for _, txt, voice, rate in keys
    ])
    return {k: res for (k, _, _, _), res in zip(keys, results)}


@st.cache_data(show_spinner=False)
def get_cached_edge_audio_v2(bundle_json: str) -> dict:
    data = json.loads(bundle_json)
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_generate_segment_audio_v2(data["scripts"], data["soon_parts"]))
    finally:
        loop.close()


def build_idle_announcement_scripts(
    line_name: str,
    through_line: str,
    terminal_sta: str,
    kana_map: dict,
) -> dict:
    line_jp_speech = LINE_SPEECH_JP.get(line_name, line_name)
    line_jp_disp = get_line_jp_disp(line_name)
    line_en_disp = LINE_EN_DISPLAY.get(line_name, line_name)
    line_en_speech = LINE_EN_SPEECH.get(line_name, line_name)

    term_jp_speech = get_station_jp_speech(terminal_sta, kana_map)
    term_en_disp = get_station_en_display(terminal_sta)
    term_en_speech = get_station_en_speech(terminal_sta)

    if through_line:
        th_jp_speech = LINE_SPEECH_JP.get(through_line, through_line)
        th_jp_disp = get_line_jp_disp(through_line)
        th_en_disp = LINE_EN_DISPLAY.get(through_line, through_line)
        th_en_speech = LINE_EN_SPEECH.get(through_line, through_line)
        return {
            "jp": f"この電車は、{th_jp_speech}直通、{line_jp_speech}、{term_jp_speech}行きです。",
            "jp_disp": f"この電車は、{th_jp_disp}直通、{line_jp_disp}、{terminal_sta}行きです。",
            "en_speech": f"This is the {line_en_speech} bound for {term_en_speech}, with through service to the {th_en_speech}.",
            "en_disp": f"This is the {line_en_disp} bound for {term_en_disp}, with through service to the {th_en_disp}.",
        }
    return {
        "jp": f"この電車は、{line_jp_speech}、{term_jp_speech}行きです。",
        "jp_disp": f"この電車は、{line_jp_disp}、{terminal_sta}行きです。",
        "en_speech": f"This is the {line_en_speech} bound for {term_en_speech}.",
        "en_disp": f"This is the {line_en_disp} bound for {term_en_disp}.",
    }


async def _generate_idle_audio_pair(jp_text: str, en_text: str) -> dict:
    jp_b64, en_b64 = await asyncio.gather(
        _synthesize_edge_tts_b64(jp_text, "ja-JP-NanamiNeural", "+3%"),
        _synthesize_edge_tts_b64(en_text, "en-US-JennyNeural", "+0%"),
    )
    return {"jp": jp_b64, "en": en_b64}


@st.cache_data(show_spinner=False)
def get_cached_idle_audio(jp_text: str, en_text: str) -> dict:
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_generate_idle_audio_pair(jp_text, en_text))
    finally:
        loop.close()


def render_lcd_page():
    station_kana = get_station_kana()
    facilities = get_facilities()
    line_colors = get_line_colors()
    lines_data = get_lines_data()

    st.title("🚆 水素鉄道 車内LCD・自動放送シミュレーター")
    st.caption("路線・方向・出発駅を選択してください。分岐がある路線はLCD下のボタンで進路を選べます（直通先へ入るとLCDが自動で切り替わります）。")

    col1, col2, col3 = st.columns(3)
    with col1:
        selected_line = st.selectbox("1. 路線を選択", list(LINES_STATIONS.keys()), key="lcd_line")

    base_stations = LINES_STATIONS[selected_line]
    if selected_line == "霧ヶ峰線":
        dir_forward = "風見野・前哨基地方面（南辺線直通・下り）"
        dir_backward = f"{base_stations[0]}方面（上り）"
    elif selected_line == "南辺線":
        dir_forward = f"{base_stations[-1]}方面（下り）"
        dir_backward = "風見野・深淵口方面（霧ヶ峰線直通・上り）"
    elif selected_line == "晴海坂線":
        dir_forward = f"{base_stations[-1]}方面（下り）"
        dir_backward = "砂炭江・速見方面（上り・中央都市線直通分岐あり）"
    elif selected_line == "中央都市線":
        dir_forward = f"{base_stations[-1]}方面（下り）"
        dir_backward = "速見・東晴海坂方面（上り・晴海坂線直通分岐あり）"
    else:
        dir_forward = f"{base_stations[-1]}方面（下り）"
        dir_backward = f"{base_stations[0]}方面（上り）"

    with col2:
        selected_dir = st.selectbox("2. 方向を選択", [dir_forward, dir_backward], key="lcd_dir")

    is_forward = (selected_dir == dir_forward)
    ordered_stations = base_stations if is_forward else list(reversed(base_stations))

    with col3:
        selected_depart = st.selectbox("3. 出発駅を選択", ordered_stations[:-1], key="lcd_depart")

    branch_station, auto_through_note, branch_options = get_route_branch_options(
        selected_line=selected_line,
        is_forward=is_forward,
        depart_sta=selected_depart,
        lines_data=lines_data,
    )

    branch_state_key = f"lcd_branch_{selected_line}_{is_forward}_{branch_station}"
    if branch_state_key not in st.session_state or st.session_state[branch_state_key] >= len(branch_options):
        st.session_state[branch_state_key] = 0

    chosen_branch = branch_options[st.session_state[branch_state_key]]
    raw_segments = chosen_branch["raw_segments"]
    terminal_station = chosen_branch["dest"]

    if len(branch_options) > 1:
        st.info(f"🔀 分岐駅「{branch_station}」あり ／ 現在の進路：**{chosen_branch['label']}**（出発前にLCD下のボタンで変更できます）")
    elif auto_through_note:
        st.info(auto_through_note)

    with st.expander("⚙️ アナウンス・音声設定（タイミング調整）", expanded=False):
        s_col1, s_col2, s_col3 = st.columns(3)
        with s_col1:
            voice_choices = ["ブラウザ音声（すぐ動く・連続運転可）"]
            if HAS_EDGE_TTS:
                voice_choices.insert(0, "edge-tts（高音質アナウンサー声）")
            voice_mode = st.radio("音声エンジン", voice_choices, key="lcd_voice_mode")
            if not HAS_EDGE_TTS:
                st.caption("※ `edge-tts` を requirements.txt に追加すると高音質声が使えます。")
        with s_col2:
            target_finish_before = st.slider("まもなく放送の終了目標（到着何秒前）", 3, 15, 5, key="lcd_finish_sec_v2")
        with s_col3:
            short_threshold = st.slider("「まもなく」のみにする区間秒数（以下）", 20, 45, 35, key="lcd_short_sec")

    use_edge = voice_mode.startswith("edge-tts") and HAS_EDGE_TTS

    route_stations = []
    seg_route_spans = []
    if raw_segments:
        first_u, _, _, first_line = raw_segments[0]
        first_color = line_colors.get(first_line, "#2563EB")
        first_num = get_station_number(first_line, first_u)
        route_stations.append({
            "name": first_u,
            "en": get_station_en_display(first_u),
            "code": first_num["code"],
            "isSkip": False,
            "lineColor": first_color,
            "prevEdgeColor": "#CBD5E1",
            "nextEdgeColor": first_color,
            "cumSecFromStart": 0.0,
            "transfers": get_transfers_for_station(first_u, first_line, LINES_STATIONS, line_colors),
            "switchToLineName": "",
            "switchToLineColor": "",
        })

        cum_total = 0.0
        for idx_s, (u_s, v_s, sec_s, line_s) in enumerate(raw_segments):
            from_r_idx = len(route_stations) - 1
            seg_color = line_colors.get(line_s, "#2563EB")
            route_stations[from_r_idx]["nextEdgeColor"] = seg_color

            if line_s == "桜町線(快速)":
                for sk_name, sk_offset in _compute_rapid_skipped_stops(u_s, v_s, sec_s, lines_data):
                    sk_num = get_station_number("桜町線(快速)", sk_name)
                    route_stations.append({
                        "name": sk_name,
                        "en": get_station_en_display(sk_name),
                        "code": sk_num["code"],
                        "isSkip": True,
                        "lineColor": seg_color,
                        "prevEdgeColor": seg_color,
                        "nextEdgeColor": seg_color,
                        "cumSecFromStart": round(cum_total + sk_offset, 2),
                        "transfers": [],
                        "switchToLineName": "",
                        "switchToLineColor": "",
                    })

            cum_total += float(sec_s)
            next_l = raw_segments[idx_s + 1][3] if (idx_s + 1 < len(raw_segments)) else ""
            will_sw = bool(next_l and next_l != line_s)
            excl = [next_l] if will_sw else None
            v_num = get_station_number(line_s, v_s)
            next_edge_c = line_colors.get(next_l, seg_color) if next_l else seg_color
            route_stations.append({
                "name": v_s,
                "en": get_station_en_display(v_s),
                "code": v_num["code"],
                "isSkip": False,
                "lineColor": seg_color,
                "prevEdgeColor": seg_color,
                "nextEdgeColor": next_edge_c,
                "cumSecFromStart": round(cum_total, 2),
                "transfers": get_transfers_for_station(v_s, line_s, LINES_STATIONS, line_colors, exclude_lines=excl),
                "switchToLineName": get_short_line_name(next_l) if will_sw else "",
                "switchToLineColor": line_colors.get(next_l, "#2563EB") if will_sw else "",
            })
            to_r_idx = len(route_stations) - 1
            seg_route_spans.append((from_r_idx, to_r_idx))

    segments = []
    for i, (u, v, sec, seg_line) in enumerate(raw_segments):
        future_through_line = ""
        for _, _, _, fline in raw_segments[i + 1:]:
            if fline != seg_line:
                future_through_line = fline
                break

        switched_from = raw_segments[i - 1][3] if (i > 0 and raw_segments[i - 1][3] != seg_line) else ""
        next_seg_line = raw_segments[i + 1][3] if (i + 1 < len(raw_segments)) else ""
        will_switch_at_v = bool(next_seg_line and next_seg_line != seg_line)

        exclude_for_transfer = [next_seg_line] if will_switch_at_v else None
        transfers = get_transfers_for_station(
            v, seg_line, LINES_STATIONS, line_colors, exclude_lines=exclude_for_transfer
        )
        from_transfers = get_transfers_for_station(
            u, seg_line, LINES_STATIONS, line_colors
        )

        is_terminal = (i == len(raw_segments) - 1)
        is_major = (len(transfers) >= 2)
        remaining_stops = [r[1] for r in raw_segments[i:]]
        u_num_info = get_station_number(seg_line, u)
        v_num_info = get_station_number(seg_line, v)

        scripts = build_announcement_scripts(
            line_name=seg_line,
            through_line=future_through_line,
            next_sta=v,
            next_sta_num=v_num_info,
            terminal_sta=terminal_station,
            remaining_stops=remaining_stops,
            kana_map=station_kana,
            transfers=transfers,
            is_major=is_major,
            is_terminal=is_terminal,
            include_greet=(sec > short_threshold),
            include_manner=(sec >= 55),
        )
        soon_parts = build_soon_parts(scripts)
        idle_scripts = build_idle_announcement_scripts(
            line_name=seg_line,
            through_line=future_through_line,
            terminal_sta=terminal_station,
            kana_map=station_kana,
        )

        through_note = f"{v}からこのまま「{next_seg_line}」へ直通運転します" if will_switch_at_v else ""
        t_jp, t_en, t_col = get_train_type_info(seg_line)
        from_r_idx, to_r_idx = seg_route_spans[i]

        segments.append({
            "from": u,
            "fromKana": station_kana.get(u, u),
            "fromEn": get_station_en_display(u),
            "fromNumPrefix": u_num_info["prefix"],
            "fromNumVal": u_num_info["num"],
            "fromTransfers": from_transfers,
            "fromFacility": facilities.get(u, ""),
            "fromRouteIdx": from_r_idx,
            "to": v,
            "toKana": station_kana.get(v, v),
            "toEn": get_station_en_display(v),
            "toNumPrefix": v_num_info["prefix"],
            "toNumVal": v_num_info["num"],
            "toNumCode": v_num_info["code"],
            "toRouteIdx": to_r_idx,
            "duration": sec,
            "lineName": seg_line,
            "lineNameShort": get_short_line_name(seg_line),
            "lineEn": LINE_EN_DISPLAY.get(seg_line, seg_line),
            "lineColor": line_colors.get(seg_line, "#2563EB"),
            "trainTypeJp": t_jp,
            "trainTypeEn": t_en,
            "trainTypeColor": t_col,
            "throughLine": get_short_line_name(future_through_line) if future_through_line else "",
            "throughLineEn": LINE_EN_DISPLAY.get(future_through_line, "") if future_through_line else "",
            "switchedFrom": switched_from,
            "throughNote": through_note,
            "transfers": transfers,
            "facility": facilities.get(v, ""),
            "isMajor": is_major,
            "isTerminal": is_terminal,
            "scripts": scripts,
            "soonParts": soon_parts,
            "idleScripts": idle_scripts,
            "audio": None,
            "idleAudio": None,
        })

    door_audio = None
    if use_edge and segments:
        with st.spinner("高音質アナウンス音声を生成中...（2回目以降はキャッシュで即時再生）"):
            try:
                door_audio = get_cached_door_audio()
                for seg in segments:
                    bundle = {"scripts": seg["scripts"], "soon_parts": seg["soonParts"]}
                    seg["audio"] = get_cached_edge_audio_v2(json.dumps(bundle, ensure_ascii=False))
                    seg["idleAudio"] = get_cached_idle_audio(
                        seg["idleScripts"]["jp"], seg["idleScripts"]["en_speech"]
                    )
            except Exception as e:
                st.warning(f"edge-ttsの生成に失敗したためブラウザ音声に切り替えます: {e}")
                use_edge = False

    payload = {
        "terminalJp": terminal_station,
        "terminalEn": get_station_en_display(terminal_station),
        "targetFinishBefore": target_finish_before,
        "shortThreshold": short_threshold,
        "useEdge": use_edge,
        "doorScripts": DOOR_SCRIPTS,
        "doorAudio": door_audio,
        "routeStations": route_stations,
        "segments": segments,
    }

    payload_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html_code = LCD_HTML_TEMPLATE.replace("__PAYLOAD_JSON__", payload_json)
    components.html(html_code, height=800, scrolling=True)

    if len(branch_options) > 1:
        st.markdown(f"#### 🔀 分岐・直通先の選択（分岐駅：{branch_station} ／ 出発前に選択）")
        btn_cols = st.columns(len(branch_options))
        current_idx = st.session_state[branch_state_key]
        for idx, opt in enumerate(branch_options):
            is_selected = (idx == current_idx)
            prefix = "✅ " if is_selected else "🚆 "
            with btn_cols[idx]:
                if st.button(
                    prefix + opt["label"],
                    key=f"btn_{branch_state_key}_{idx}",
                    type="primary" if is_selected else "secondary",
                    use_container_width=True,
                ):
                    st.session_state[branch_state_key] = idx
                    st.rerun()


# ==========================================
# 7. メイン画面（サイドバーでページ切り替え）
# ==========================================
def main():
    st.sidebar.title("🚃 水素鉄道アプリ")
    page = st.sidebar.radio(
        "機能を選択",
        [
            "🗺️ 乗換案内・路線図",
            "🚆 車内LCD・自動放送",
            "📊 乗降客数ランキング",
        ],
    )

    if page == "🚆 車内LCD・自動放送":
        render_lcd_page()
        return

    _, station_lines = build_graph()
    station_kana = get_station_kana()
    line_colors = get_line_colors()
    all_stations = sorted(list(station_lines.keys()), key=lambda s: station_kana.get(s, s))

    if page == "🗺️ 乗換案内・路線図":
        st.title("🗺️ 水素鉄道 乗換案内・路線図 (ver5.8)")

        c1, c2, c3 = st.columns([1.2, 1.2, 1.0])
        with c1:
            start_sta = st.selectbox(
                "出発駅",
                all_stations,
                format_func=lambda s: f"{s} ({station_kana.get(s, '')})",
                index=all_stations.index("一ノ瀬") if "一ノ瀬" in all_stations else 0,
            )
        with c2:
            end_sta = st.selectbox(
                "到着駅",
                all_stations,
                format_func=lambda s: f"{s} ({station_kana.get(s, '')})",
                index=all_stations.index("東都") if "東都" in all_stations else 1,
            )
        with c3:
            mode = st.radio("検索条件", ["時間優先", "乗換回数優先"], horizontal=True)

        highlight = None
        if start_sta == end_sta:
            st.info("出発駅と到着駅が同じです。別の駅を選択してください。")
        else:
            priority = "fast" if mode == "時間優先" else "trans"
            steps, total_sec, trans_cnt, visited_stas = search_route(start_sta, end_sta, priority)
            highlight = set(visited_stas)

            mins, secs = divmod(total_sec, 60)
            time_str = f"{mins}分{secs}秒" if mins > 0 else f"{secs}秒"
            m1, m2, m3 = st.columns(3)
            m1.metric("所要時間", time_str, f"合計 {total_sec}秒")
            m2.metric("乗換回数", f"{trans_cnt}回")
            m3.metric("経由駅数", f"{len(visited_stas)}駅")

            st.subheader("乗換ルート詳細")
            for step in steps:
                if step["type"] == "ride":
                    default_color = "#2E8B57" if "連絡" in step["line"] else "#334155"
                    color = line_colors.get(step["line"], default_color)
                    direction = get_direction(step["line"], step["from"], step["to"])
                    dir_text = f"（{direction}）" if direction else ""
                    from_code = get_station_number(step["line"], step["from"])["code"]
                    to_code = get_station_number(step["line"], step["to"])["code"]
                    st.markdown(
                        f"""
                        <div style="border-left: 6px solid {color}; padding: 10px 14px; margin: 6px 0;
                                    background: #F8FAFC; color: #0F172A; border-radius: 6px;
                                    border: 1px solid #CBD5E1; border-left-width: 6px;">
                          <strong style="color: #0F172A;">{step['from']} ({from_code}) → {step['to']} ({to_code})</strong> 
                          <span style="background:{color}; color:#FFFFFF; padding:2px 8px; border-radius:4px;
                                       font-size:0.85em; font-weight:700; text-shadow: 0 1px 2px rgba(0,0,0,0.35);">
                            {step['line']}
                          </span>
                          <span style="color: #1E293B; font-weight: 600;">{dir_text}</span> 
                          <span style="color: #475569;">（{len(step['stations'])-1}区間・{step['sec']}秒）</span>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                elif step["type"] == "through":
                    st.info(f"🔄 {step['from']}で {step['label']}（乗換不要）")
                else:
                    st.warning(f"🚶 {step['from']} → {step['to']}：{step['label']}（{step['sec']}秒）")

        st.divider()
        st.subheader("路線図")
        fig = draw_railway_map(highlight_stations=highlight)
        st.pyplot(fig, use_container_width=True)
        plt.close(fig)

        st.divider()
        st.subheader("📏 路線別 総延長ランキング（毎秒8ブロック換算）")
        st.caption(f"各区間の所要秒数 × {BLOCKS_PER_SEC}ブロック/秒 から概算した総延長です（1,000ブロック = 1.00km換算）。")
        df_through_len, df_solo_len = build_line_length_rankings()
        tab_through, tab_solo = st.tabs(["🔀 直通ありver（直通系統＋単独路線）", "🚃 直通なしver（路線単体）"])
        with tab_through:
            st.dataframe(df_through_len, use_container_width=True)
        with tab_solo:
            st.dataframe(df_solo_len, use_container_width=True)

    elif page == "📊 乗降客数ランキング":
        st.title("📊 水素鉄道 駅別乗降客数推計")
        df = simulate_ridership()

        merge_tanikami = st.checkbox("谷上町・谷上三丁目を合算して表示する", value=True)
        if merge_tanikami and {"谷上町", "谷上三丁目"}.issubset(set(df["駅名"])):
            t1 = df[df["駅名"] == "谷上町"].iloc[0]
            t2 = df[df["駅名"] == "谷上三丁目"].iloc[0]
            merged_row = pd.DataFrame([{
                "駅名": "谷上（谷上町＋谷上三丁目）",
                "乗降客数(推計)": int(t1["乗降客数(推計)"] + t2["乗降客数(推計)"]),
                "発着需要": int(t1["発着需要"] + t2["発着需要"]),
                "乗換需要": int(t1["乗換需要"] + t2["乗換需要"]),
                "都市度スコア": round(max(t1["都市度スコア"], t2["都市度スコア"]), 1),
                "路線数": int(t1["路線数"] + t2["路線数"]),
                "主要施設": f"{t1['主要施設']} / {t2['主要施設']}".replace(" / -", "").replace("- / ", ""),
            }])
            df_show = pd.concat([df[~df["駅名"].isin(["谷上町", "谷上三丁目"])], merged_row], ignore_index=True)
            df_show = df_show.sort_values("乗降客数(推計)", ascending=False).reset_index(drop=True)
            df_show.index = df_show.index + 1
            df_show.index.name = "順位"
        else:
            df_show = df

        st.dataframe(df_show, use_container_width=True, height=650)


if __name__ == "__main__":
    main()