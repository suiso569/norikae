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
# 1. 路線・駅名・施設・座標・ナンバリングデータ (ver5.8)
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
        "霧ヶ峰線": "#FF0000",
        "南辺線": "#8A2BE2",
        "新都心線": "#8B4513",
        "中央都市線": "#228B22",
        "東都線": "#00CED1",
        "中央新幹線": "#DAA520",
        "晴海坂線": "#808080"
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
    return {
        "一ノ瀬": (0, 20), "境港": (2.2, 20), "谷上町": (4.5, 20), "第1拠点": (7.8, 20),
        "晴海坂": (9.8, 20), "滝沢": (11.8, 20), "終宮": (13.8, 20), "新蒼海宮": (15.8, 20), "蒼海宮": (18.0, 20),
        "雪境": (18.0, 22.2), "氷見峰": (18.0, 24.4), "深淵口": (18.0, 26.6),
        "東晴海坂": (9.8, 22.2),
        "荒山村": (6, 24), "桜町一丁目": (6, 22), "谷上三丁目": (6, 20), "白浜崎": (6, 17.5),
        "砂炭江": (6, 15), "霧ヶ峰": (6, 12), "霧ヶ峰湖": (6, 9.5), "東都": (6, 7),
        "風見野": (6, 4.5), "北茜ヶ原": (6, 2.5), "茜ヶ原": (6, 0.5), "南部海岸": (6, -1.5), "ポータルシティ": (6, -3.5),
        "桜坂": (0, 17.5), "緑山": (0, 15), "旭ヶ丘": (3, 12), "速見": (4.2, 13.5),
        "西霧ヶ峰": (9.8, 11), "亀浜": (13.8, 12), "南新都町": (11.5, 11), "新都町": (11.5, 9),
        "朝凪南": (9.8, 8.2), "朝凪": (9.8, 7), "七瀬": (13.8, 7), "坂柳": (16.5, 7),
        "前哨基地": (13.8, 4.5)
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
# 2. 路線図描画関数
# ==========================================
def draw_railway_map(highlight_stations=None):
    coords = get_station_coords()
    colors = get_line_colors()
    facilities = get_facilities()

    fig, ax = plt.subplots(figsize=(18, 23), dpi=150)
    fig.patch.set_facecolor('#F8FAFC')
    ax.set_facecolor('#F8FAFC')
    ax.grid(True, which='both', color='#E2E8F0', linestyle='-', linewidth=0.8, zorder=0)

    def plot_route(pts, color, lw=5, ls='-', zorder=3, label=None):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ax.plot(xs, ys, color=color, linewidth=lw, linestyle=ls,
                solid_capstyle='round', solid_joinstyle='round', zorder=zorder, label=label)

    plot_route([coords[s] for s in LINES_STATIONS["中央線"]], colors["中央線"], lw=6.5, zorder=4, label="中央線")

    s_rapid = LINES_STATIONS["桜町線(快速)"]
    plot_route([(5.82, coords[s][1]) for s in s_rapid], colors["桜町線(快速)"], lw=5.5, zorder=4, label="桜町線(快速)")

    s_local = LINES_STATIONS["桜町線(各停)"]
    plot_route([(6.10, coords[s][1]) for s in s_local], colors["桜町線(各停)"], lw=5.5, zorder=4, label="桜町線(各停)")

    plot_route([(6.10, 15), (9.8, 15), (9.8, 20), (9.8, 22.2)], colors["晴海坂線"], lw=4.5, label="晴海坂線")
    # 晴海坂⇔速見 連絡線（晴海坂〜砂炭江間の分岐から速見へ：砂炭江側からは進入不可）
    plot_route(
        [(9.8, 18.2), (9.8, 16.3), (4.2, 16.3), (4.2, 13.5)],
        "#2E8B57", lw=4.0, ls='-.', zorder=3, label="連絡線(晴海坂⇔速見)"
    )

    plot_route([(6.10, 17.5), (15.8, 17.5), (15.8, 20)], colors["中央新幹線"], lw=4.5, ls='--', label="中央新幹線")
    plot_route([(0, 20), (0, 17.5), (0, 15), (0, 12), (3, 12), (6, 12), (13.8, 12)], colors["東西線"], lw=5, label="東西線")
    # 霧ヶ峰線（深淵口〜氷見峰〜雪境〜蒼海宮〜亀浜〜西霧ヶ峰〜南新都町〜霧ヶ峰湖〜東都〜風見野）
    plot_route(
        [(18.0, 26.6), (18.0, 24.4), (18.0, 22.2), (18.0, 20), (18.0, 12), (13.8, 12),
         (13.8, 11.35), (9.8, 11.35), (9.8, 11.0), (11.5, 11.0), (11.5, 10.2),
         (9.2, 9.5), (6.36, 9.5), (6.36, 7), (6.36, 4.5)],
        colors["霧ヶ峰線"], lw=5, zorder=4, label="霧ヶ峰線(風見野で南辺線へ直通)"
    )
    plot_route([(6.36, 4.5), (13.8, 4.5)], colors["南辺線"], lw=5, zorder=4, label="南辺線(霧ヶ峰線と直通)")
    plot_route([(13.8, 20), (13.8, 12), (11.5, 12), (11.5, 9), (9.8, 9), (9.8, 7.12), (6, 7.12)], colors["新都心線"], lw=5, label="新都心線")
    plot_route([(4.2, 13.5), (6, 12), (9.8, 11), (11.5, 10.85), (10.6, 8.2), (9.8, 8.2), (9.8, 7)], colors["中央都市線"], lw=4.5, label="中央都市線")
    plot_route([(9.8, 11), (11.5, 9), (13.8, 9), (13.8, 7), (13.8, 4.5)], colors["南北線"], lw=4.5, label="南北線")
    plot_route([(6, 6.88), (9.8, 6.88), (13.8, 6.88), (16.5, 6.88)], colors["東都線"], lw=5, label="東都線")

    plot_route([(4.5, 20), (6, 20)], "#4CAF50", lw=3.2, ls=':', zorder=5, label="徒歩連絡")
    plot_route([(11.5, 9), (11.5, 11)], "#4CAF50", lw=3.2, ls=':', zorder=5)

    station_lines_count = {}
    for line, stas in LINES_STATIONS.items():
        for s in stas:
            station_lines_count[s] = station_lines_count.get(s, 0) + 1

    rapid_stops = set(LINES_STATIONS["桜町線(快速)"])
    local_stops = set(LINES_STATIONS["桜町線(各停)"])

    for sta, (x, y) in coords.items():
        is_transfer = station_lines_count.get(sta, 0) > 1
        is_highlighted = highlight_stations and sta in highlight_stations

        if sta in local_stops or sta in rapid_stops:
            if sta == "東都":
                rect = mpatches.FancyBboxPatch(
                    (5.68, y - 0.22), 0.82, 0.44,
                    boxstyle="round,pad=0.05,rounding_size=0.15",
                    facecolor="#FFF9C4" if is_highlighted else "white",
                    edgecolor="#FF0000" if is_highlighted else "#1E293B",
                    linewidth=3 if is_highlighted else 2.2, zorder=6
                )
                ax.add_patch(rect)
            elif sta in ["霧ヶ峰湖", "風見野"]:
                rect = mpatches.FancyBboxPatch(
                    (6.00, y - 0.20), 0.48, 0.40,
                    boxstyle="round,pad=0.04,rounding_size=0.14",
                    facecolor="#FFF9C4" if is_highlighted else "white",
                    edgecolor="#FF0000" if is_highlighted else "#1E293B",
                    linewidth=3 if is_highlighted else 2.2, zorder=6
                )
                ax.add_patch(rect)
            elif sta in local_stops and sta in rapid_stops:
                rect = mpatches.FancyBboxPatch(
                    (5.68, y - 0.22), 0.56, 0.44,
                    boxstyle="round,pad=0.05,rounding_size=0.15",
                    facecolor="#FFF9C4" if is_highlighted else "white",
                    edgecolor="#FF0000" if is_highlighted else "#1E293B",
                    linewidth=3 if is_highlighted else 2.2, zorder=6
                )
                ax.add_patch(rect)
            elif sta in local_stops:
                ax.scatter(6.10, y, s=170, facecolor="#FFF9C4" if is_highlighted else "white",
                           edgecolor="#FF0000" if is_highlighted else colors["桜町線(各停)"],
                           linewidth=2.5, zorder=6)
                if is_transfer:
                    ax.scatter(6.10, y, s=230, facecolor="white", edgecolor="#1E293B", linewidth=2.2, zorder=6)
            elif sta in rapid_stops:
                ax.scatter(5.82, y, s=180, facecolor="#FFF9C4" if is_highlighted else "white",
                           edgecolor="#FF0000" if is_highlighted else colors["桜町線(快速)"],
                           linewidth=2.5, zorder=6)
        else:
            size = 240 if is_transfer else 150
            edge_c = "#FF0000" if is_highlighted else ("#1E293B" if is_transfer else "#334155")
            face_c = "#FFF9C4" if is_highlighted else "white"
            ax.scatter(x, y, s=size, facecolor=face_c, edgecolor=edge_c,
                       linewidth=3 if is_highlighted else 2.2, zorder=6)

        offset_x, offset_y = 0.0, 0.42
        ha, va = 'center', 'bottom'

        if sta in ["一ノ瀬", "境港", "谷上町", "第1拠点", "滝沢", "終宮", "新蒼海宮"]:
            offset_x, offset_y, ha, va = 0.0, 0.42, 'center', 'bottom'
        elif sta == "蒼海宮":
            offset_x, offset_y, ha, va = 0.42, 0.0, 'left', 'center'
        elif sta in ["雪境", "氷見峰", "深淵口"]:
            offset_x, offset_y, ha, va = -0.42, 0.0, 'right', 'center'
        elif sta == "晴海坂":
            offset_x, offset_y, ha, va = -0.35, -0.38, 'right', 'top'
        elif sta == "東晴海坂":
            offset_x, offset_y, ha, va = 0.0, 0.38, 'center', 'bottom'
        elif sta in ["荒山村", "桜町一丁目", "白浜崎", "砂炭江", "霧ヶ峰湖", "東都", "風見野", "北茜ヶ原", "茜ヶ原", "南部海岸", "ポータルシティ"]:
            offset_x, offset_y, ha, va = -0.48, 0.0, 'right', 'center'
        elif sta == "谷上三丁目":
            offset_x, offset_y, ha, va = 0.48, -0.35, 'left', 'top'
        elif sta == "霧ヶ峰":
            offset_x, offset_y, ha, va = -0.48, -0.35, 'right', 'top'
        elif sta in ["桜坂", "緑山"]:
            offset_x, offset_y, ha, va = -0.4, 0.0, 'right', 'center'
        elif sta == "旭ヶ丘":
            offset_x, offset_y, ha, va = 0.0, 0.38, 'center', 'bottom'
        elif sta == "速見":
            offset_x, offset_y, ha, va = -0.35, 0.25, 'right', 'bottom'
        elif sta == "西霧ヶ峰":
            offset_x, offset_y, ha, va = -0.35, 0.45, 'right', 'bottom'
        elif sta == "南新都町":
            offset_x, offset_y, ha, va = 0.35, 0.25, 'left', 'bottom'
        elif sta == "新都町":
            offset_x, offset_y, ha, va = 0.38, -0.15, 'left', 'top'
        elif sta == "朝凪南":
            offset_x, offset_y, ha, va = -0.38, 0.0, 'right', 'center'
        elif sta == "朝凪":
            offset_x, offset_y, ha, va = 0.0, -0.45, 'center', 'top'
        elif sta == "亀浜":
            offset_x, offset_y, ha, va = 0.42, 0.25, 'left', 'bottom'
        elif sta == "七瀬":
            offset_x, offset_y, ha, va = 0.42, 0.25, 'left', 'bottom'
        elif sta == "坂柳":
            offset_x, offset_y, ha, va = 0.0, -0.42, 'center', 'top'
        elif sta == "前哨基地":
            offset_x, offset_y, ha, va = 0.42, 0.0, 'left', 'center'

        label_text = f"★{sta}" if sta in facilities else sta
        if sta == "風見野":
            label_text += " (直通境界)"
        bbox_props = dict(boxstyle="round,pad=0.2", fc="#FEF08A" if is_highlighted else "white",
                          ec="#F59E0B" if is_highlighted else "none", alpha=0.88)

        ax.text(x + offset_x, y + offset_y, label_text, fontsize=10.5, fontweight='bold',
                color='#0F172A', ha=ha, va=va, zorder=8, bbox=bbox_props)

    ax.set_title("水素鉄道 路線図 (ver5.8 - 深淵口延伸・南新都町新設・晴海坂⇔速見連絡線対応)", fontsize=18, fontweight='bold', pad=15, color='#0F172A')
    ax.set_xlim(-2.5, 21.0)
    ax.set_ylim(-5.0, 28.4)
    ax.axis('off')

    legend_elements = [Line2D([0], [0], color=c, lw=5, label=name) for name, c in colors.items()]
    legend_elements.append(Line2D([0], [0], color="#2E8B57", lw=4.0, ls="-.", label="連絡線(晴海坂⇔速見)"))
    legend_elements.append(Line2D([0], [0], color="#4CAF50", lw=3.2, ls=":", label="徒歩連絡"))
    ax.legend(handles=legend_elements, loc='lower right', ncol=3, fontsize=10,
              frameon=True, facecolor='white', edgecolor='#CBD5E1', title="路線凡例 (★は主要施設あり)")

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

    # 1) 直通なしver（各単独路線）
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

    # 2) 直通ありver（直通運転系統＋直通を持たない単独路線）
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

    # 単独運行系統も併載（比較用）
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
# 6. 車内LCD・自動放送モジュール (ver5.8)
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

    # 1) 霧ヶ峰線（下り）→ 風見野から南辺線へ自動直通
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

    # 2) 南辺線（上り）→ 風見野から霧ヶ峰線（深淵口行き）へ自動直通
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

    # 3) 桜町線(各停)（下り）で砂炭江を通る場合 → 砂炭江で分岐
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

    # 4) 南北線（上り）→ 西霧ヶ峰から桜町線(各停)へ分岐直通可能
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

    # 5) 東西線（下り）→ 亀浜から桜町線(各停)へ分岐直通可能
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

    # 6) 新都心線（亀浜を通る場合）→ 亀浜から桜町線(各停)へ分岐直通可能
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

    # 7) 晴海坂線（上り：東晴海坂/晴海坂発）→ 晴海坂〜砂炭江間の分岐で砂炭江行き or 中央都市線直通（速見経由・朝凪行き）を選択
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

    # 8) 中央都市線（上り：速見方面）→ 速見から連絡線で晴海坂線直通（東晴海坂行き）を選択可能（※砂炭江へは不可）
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
    """桜町線(快速)の到着前通過案内・各駅停車区間案内を日英で生成する"""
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

    # 残り全停車駅が各駅停車か判定（例：下り 茜ヶ原 → 南部海岸 → ポータルシティ）
    all_stops_from_v = (
        len(remaining_stops) >= 3
        and full_order[idx_v:idx_v + len(remaining_stops)] == remaining_stops
    )

    # 先頭から途中駅まで各駅停車で、その後に通過駅があるか判定（例：上り 南部海岸 → 茜ヶ原 まで各駅）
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

    # 発車時の停車駅案内（各駅に止まります区間を反映）
    # 1) 終盤に連続各駅停車区間がある場合（下り：茜ヶ原より先は各駅）
    tail_all_start = None
    for k in range(len(remaining_stops) - 2):
        sub_rem = remaining_stops[k:]
        s_idx = full_order.index(sub_rem[0])
        if full_order[s_idx:s_idx + len(sub_rem)] == sub_rem:
            tail_all_start = k
            break

    # 2) 序盤に連続各駅停車区間があり、その先に通過がある場合（上り：茜ヶ原までは各駅）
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
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: "Meiryo", "Yu Gothic", "Noto Sans JP", sans-serif; }
  body { background: transparent; color: #111827; padding: 4px; }

  .lcd-wrapper {
    max-width: 1020px;
    margin: 0 auto;
    border-radius: 16px;
    overflow: hidden;
    box-shadow: 0 12px 32px rgba(15, 23, 42, 0.28);
    border: 4px solid #1E293B;
    background: #F1F5F9;
  }

  .lcd-header {
    background: linear-gradient(180deg, #1E2022 0%, #2C3035 100%);
    color: #FFFFFF;
    min-height: 186px;
    display: flex;
    position: relative;
    border-bottom: 5px solid var(--line-color);
    transition: border-color 0.6s ease;
  }

  .header-left {
    width: 272px;
    flex-shrink: 0;
    padding: 12px 14px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: stretch;
    text-align: center;
    gap: 7px;
    border-right: 12px solid var(--line-color);
    background: #141618;
    transition: border-color 0.6s ease;
  }

  .line-pill {
    width: 100%;
    background: var(--line-color);
    color: #FFFFFF;
    font-size: 22px;
    font-weight: 900;
    line-height: 1.2;
    padding: 8px 10px;
    border-radius: 8px;
    letter-spacing: 0.03em;
    text-shadow: 0 1px 3px rgba(0,0,0,0.45);
    box-shadow: 0 2px 6px rgba(0,0,0,0.35);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    transition: background-color 0.6s ease;
  }
  .line-pill.lp-md { font-size: 19px; }
  .line-pill.lp-sm { font-size: 16.5px; }

  .through-pill {
    width: 100%;
    font-size: 13.5px;
    font-weight: 800;
    padding: 4px 8px;
    border-radius: 6px;
    color: #FFFFFF;
    text-shadow: 0 1px 2px rgba(0,0,0,0.45);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    display: none;
  }

  .dir-box {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding-top: 2px;
  }

  .dir-jp {
    font-size: 27px;
    font-weight: 900;
    line-height: 1.18;
    color: #FFFFFF;
    letter-spacing: 0.02em;
    word-break: keep-all;
  }
  .dir-jp.dj-md { font-size: 23px; }
  .dir-jp.dj-sm { font-size: 19.5px; }

  .dir-en {
    font-size: 15px;
    font-weight: 700;
    color: #E2E8F0;
    margin-top: 3px;
    line-height: 1.2;
    word-break: break-word;
  }
  .dir-en.de-sm { font-size: 13px; }

  .header-center {
    flex: 1;
    min-width: 0;
    padding: