from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd


# =========================
# 路径
# =========================

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR / "data" / "raw_logged"
OUT_DIR = BASE_DIR / "processed_full_extract"
OUT_DIR.mkdir(parents=True, exist_ok=True)

OFFICIAL_FILE = RAW_DIR / "official_details_full.json"
OPPO_FILE = RAW_DIR / "oppo_details_full.json"


# =========================
# 工具函数
# =========================

def clean_text(x: Any) -> str:
    if x is None:
        return ""
    s = str(x)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def load_json(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return [data]
    return []


def unique_keep_order(items: List[str]) -> List[str]:
    seen = set()
    out = []
    for x in items:
        x = clean_text(x)
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


def join_items(items: List[str], sep: str = " | ") -> str:
    return sep.join(unique_keep_order(items))


def safe_json_dump(x: Any) -> str:
    try:
        return json.dumps(x, ensure_ascii=False)
    except Exception:
        return ""


def parse_listing_id(rec: Dict[str, Any]) -> str:
    """
    尽量从 captured_json 或 detail_url 中找唯一 ID。
    找不到就退回 detail_url。
    """
    detail_url = clean_text(rec.get("detail_url"))

    # 先从 captured_json 中找
    for block in rec.get("captured_json", []):
        data = block.get("data")
        try:
            s = json.dumps(data, ensure_ascii=False)
        except Exception:
            continue

        for key in ["equipid", "goods_id", "serial_num", "id"]:
            m = re.search(rf'"{key}"\s*:\s*"?([A-Za-z0-9_\-]+)"?', s)
            if m:
                return m.group(1)

    # 再从 URL 中找
    for key in ["equipid", "goods_id", "id"]:
        m = re.search(rf"[?&]{key}=([^&]+)", detail_url)
        if m:
            return m.group(1)

    return detail_url or "UNKNOWN_LISTING_ID"


def parse_summary_from_all_tab_texts(all_texts: List[str]) -> Dict[str, Any]:
    """
    从所有 tab 的文本里尽量抽：
    - 价格
    - 等级
    - 稀世/奇珍数
    - 收藏数
    - 卖家
    - 状态
    """
    joined = " | ".join(all_texts)

    level = None
    price = None
    ssr_count = None
    sr_count = None
    collect_num = None
    seller = ""
    sale_status = ""
    public_end_time = ""
    selling_remain_time = ""

    m = re.search(r"(\d+)级", joined)
    if m:
        level = int(m.group(1))

    m = re.search(r"¥\s*([0-9,]+(?:\.[0-9]+)?)", joined)
    if m:
        price = float(m.group(1).replace(",", ""))

    m = re.search(r"稀世时装(\d+)", joined)
    if m:
        ssr_count = int(m.group(1))

    m = re.search(r"奇珍时装(\d+)", joined)
    if m:
        sr_count = int(m.group(1))

    m = re.search(r"(\d+)人收藏", joined)
    if m:
        collect_num = int(m.group(1))

    if "公示期" in joined:
        sale_status = "公示期"
    elif "上架中" in joined:
        sale_status = "上架中"

    m = re.search(r"卖家[:：]\s*([^|]+)", joined)
    if m:
        seller = clean_text(m.group(1))

    m = re.search(r"公示期至\s*([0-9:\-\s]+)", joined)
    if m:
        public_end_time = clean_text(m.group(1))

    m = re.search(r"出售剩余时间[:：]?\s*([^|]+)", joined)
    if m:
        selling_remain_time = clean_text(m.group(1))

    return {
        "level": level,
        "price": price,
        "ssr_count": ssr_count,
        "sr_count": sr_count,
        "collect_num": collect_num,
        "seller": seller,
        "sale_status": sale_status,
        "public_end_time": public_end_time,
        "selling_remain_time": selling_remain_time,
    }


def extract_tab_content(tab_data: Dict[str, Any]) -> Dict[str, Any]:
    dom_cards = tab_data.get("dom_cards", [])
    json_payloads = tab_data.get("json_payloads", [])

    texts = []
    imgs = []

    for c in dom_cards:
        if not isinstance(c, dict):
            continue
        t = clean_text(c.get("text"))
        img = clean_text(c.get("img"))
        if t:
            texts.append(t)
        if img:
            imgs.append(img)

    return {
        "texts": unique_keep_order(texts),
        "imgs": unique_keep_order(imgs),
        "json_payloads": json_payloads,
    }


def process_one_record(rec: Dict[str, Any]) -> Dict[str, Any]:
    channel = clean_text(rec.get("channel"))
    detail_url = clean_text(rec.get("detail_url"))
    listing_id = parse_listing_id(rec)

    tabs = rec.get("tabs", {})

    fashion = extract_tab_content(tabs.get("fashion", {}))
    role = extract_tab_content(tabs.get("role", {}))
    carry = extract_tab_content(tabs.get("carry_item", {}))
    asset = extract_tab_content(tabs.get("asset_other", {}))
    avatar = extract_tab_content(tabs.get("avatar_frame", {}))
    follower = extract_tab_content(tabs.get("follower", {}))
    home = extract_tab_content(tabs.get("home", {}))

    all_texts = (
        fashion["texts"]
        + role["texts"]
        + carry["texts"]
        + asset["texts"]
        + avatar["texts"]
        + follower["texts"]
        + home["texts"]
    )

    summary = parse_summary_from_all_tab_texts(all_texts)

    return {
        "listing_id": listing_id,
        "channel": channel,
        "detail_url": detail_url,

        # 核心摘要
        "price": summary["price"],
        "level": summary["level"],
        "ssr_count": summary["ssr_count"],
        "sr_count": summary["sr_count"],
        "collect_num": summary["collect_num"],
        "seller": summary["seller"],
        "sale_status": summary["sale_status"],
        "public_end_time": summary["public_end_time"],
        "selling_remain_time": summary["selling_remain_time"],

        # 各 tab 的全部文本
        "fashion_all_texts": join_items(fashion["texts"]),
        "role_all_texts": join_items(role["texts"]),
        "carry_all_texts": join_items(carry["texts"]),
        "asset_all_texts": join_items(asset["texts"]),
        "avatar_all_texts": join_items(avatar["texts"]),
        "follower_all_texts": join_items(follower["texts"]),
        "home_all_texts": join_items(home["texts"]),

        # 各 tab 的全部图片
        "fashion_all_imgs": join_items(fashion["imgs"]),
        "role_all_imgs": join_items(role["imgs"]),
        "carry_all_imgs": join_items(carry["imgs"]),
        "asset_all_imgs": join_items(asset["imgs"]),
        "avatar_all_imgs": join_items(avatar["imgs"]),
        "follower_all_imgs": join_items(follower["imgs"]),
        "home_all_imgs": join_items(home["imgs"]),

        # tab 统计
        "fashion_text_count": len(fashion["texts"]),
        "role_text_count": len(role["texts"]),
        "carry_text_count": len(carry["texts"]),
        "asset_text_count": len(asset["texts"]),
        "avatar_text_count": len(avatar["texts"]),
        "follower_text_count": len(follower["texts"]),
        "home_text_count": len(home["texts"]),

        # 保留原始 JSON
        "fashion_json_payloads_raw": safe_json_dump(fashion["json_payloads"]),
        "role_json_payloads_raw": safe_json_dump(role["json_payloads"]),
        "carry_json_payloads_raw": safe_json_dump(carry["json_payloads"]),
        "asset_json_payloads_raw": safe_json_dump(asset["json_payloads"]),
        "avatar_json_payloads_raw": safe_json_dump(avatar["json_payloads"]),
        "follower_json_payloads_raw": safe_json_dump(follower["json_payloads"]),
        "home_json_payloads_raw": safe_json_dump(home["json_payloads"]),

        "captured_json_raw": safe_json_dump(rec.get("captured_json", [])),
        "summary_raw": safe_json_dump(rec.get("summary", {})),
    }


def process_file(path: Path) -> pd.DataFrame:
    records = load_json(path)
    rows = [process_one_record(rec) for rec in records]
    return pd.DataFrame(rows)


def main():
    print("OFFICIAL_FILE =", OFFICIAL_FILE)
    print("OPPO_FILE =", OPPO_FILE)

    official_df = process_file(OFFICIAL_FILE)
    oppo_df = process_file(OPPO_FILE)

    official_out = OUT_DIR / "official_accounts_full_extract.csv"
    oppo_out = OUT_DIR / "oppo_accounts_full_extract.csv"

    official_df.to_csv(official_out, index=False, encoding="utf-8-sig")
    oppo_df.to_csv(oppo_out, index=False, encoding="utf-8-sig")

    print(f"saved -> {official_out} | rows = {len(official_df)}")
    print(f"saved -> {oppo_out} | rows = {len(oppo_df)}")


if __name__ == "__main__":
    main()