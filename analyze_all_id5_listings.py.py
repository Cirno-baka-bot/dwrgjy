from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd


# =========================
# 1. 基础函数
# =========================

def load_json(path: str | Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def clean_text(x: Any) -> str:
    if x is None:
        return ""
    return re.sub(r"\s+", " ", str(x)).strip()


def to_float(x: Any):
    if x is None:
        return np.nan
    if isinstance(x, (int, float)):
        v = float(x)
        if v >= 100000:
            return round(v / 100.0, 2)
        return v
    s = clean_text(x).replace("¥", "").replace("￥", "").replace(",", "")
    m = re.match(r"^([0-9]+(?:\.[0-9]+)?)\s*(w|万)$", s, flags=re.I)
    if m:
        return float(m.group(1)) * 10000
    nums = re.findall(r"[0-9]+(?:\.[0-9]+)?", s)
    if nums:
        v = float(nums[0])
        if v >= 100000:
            return round(v / 100.0, 2)
        return v
    return np.nan


def ensure_list(x: Any) -> List[Any]:
    if x is None:
        return []
    if isinstance(x, list):
        return x
    return [x]


# =========================
# 2. 详情解析
# =========================

def extract_skin_names_from_detail(detail: Dict[str, Any]) -> List[str]:
    """
    尝试从详情 JSON 中抽取皮肤名。
    因为接口结构可能变动，所以这里做多路径扫描。
    """
    hits = []

    def walk(obj: Any):
        if isinstance(obj, dict):
            keys_lower = {str(k).lower(): k for k in obj.keys()}
            name_key = None

            for k in obj.keys():
                kl = str(k).lower()
                if kl in {"skin_name", "cloth_name", "fashion_name", "name", "title"}:
                    name_key = k
                    break

            # 如果当前 dict 看起来像一件皮肤/时装
            text_keys = " ".join(keys_lower.keys())
            if any(kw in text_keys for kw in ["skin", "cloth", "fashion", "rarity", "costume"]):
                if name_key is not None:
                    val = clean_text(obj.get(name_key))
                    if val:
                        hits.append(val)

            for v in obj.values():
                walk(v)

        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(detail)

    # 去重保序
    seen = set()
    out = []
    for x in hits:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def extract_listing_table(cards: List[Dict[str, Any]], details: List[Dict[str, Any]]) -> pd.DataFrame:
    detail_map = {str(x["listing_id"]): x.get("detail", {}) for x in details}

    rows = []
    for row in cards:
        lid = str(row.get("listing_id", ""))
        detail = detail_map.get(lid, {})
        skins = extract_skin_names_from_detail(detail)

        rows.append({
            "channel": clean_text(row.get("channel")),
            "listing_id": lid,
            "title": clean_text(row.get("title")),
            "price": to_float(row.get("price")),
            "server_name": clean_text(row.get("server_name")),
            "status": clean_text(row.get("status")),
            "desc": clean_text(row.get("desc")),
            "view_num": to_float(row.get("view_num")),
            "collect_num": to_float(row.get("collect_num")),
            "skin_count_detected": len(skins),
            "skin_names": " | ".join(skins[:200]),
        })

    return pd.DataFrame(rows)


# =========================
# 3. 账号规模划分
# =========================

def classify_size(price: float, skin_count: int) -> str:
    """
    暂时用价格 + 检测到的皮肤数做弱规则划分。
    等你抓到更完整字段后，可替换成角色数/金皮数/限定数。
    """
    score = 0

    if pd.notna(price):
        if price >= 3000:
            score += 3
        elif price >= 1200:
            score += 2
        elif price >= 400:
            score += 1

    if skin_count >= 80:
        score += 3
    elif skin_count >= 35:
        score += 2
    elif skin_count >= 10:
        score += 1

    if score <= 1:
        return "small"
    elif score <= 3:
        return "medium"
    return "large"


# =========================
# 4. 全市场分析
# =========================

def analyze_market(df: pd.DataFrame, outdir: Path):
    df = df.copy()

    df["account_size"] = df.apply(
        lambda r: classify_size(r["price"], r["skin_count_detected"]),
        axis=1,
    )

    summary = {
        "total_listings": int(len(df)),
        "official_count": int((df["channel"] == "official").sum()),
        "oppo_count": int((df["channel"] == "oppo").sum()),
        "official_avg_price": float(df.loc[df["channel"] == "official", "price"].dropna().mean()) if (df["channel"] == "official").any() else None,
        "oppo_avg_price": float(df.loc[df["channel"] == "oppo", "price"].dropna().mean()) if (df["channel"] == "oppo").any() else None,
        "overall_median_price": float(df["price"].dropna().median()) if df["price"].notna().any() else None,
    }

    # 各规模分布
    size_dist = df.groupby(["channel", "account_size"], dropna=False).size().reset_index(name="count")

    # 高频皮肤
    skin_counter = {}
    for s in df["skin_names"].fillna(""):
        for x in s.split("|"):
            name = clean_text(x)
            if not name:
                continue
            skin_counter[name] = skin_counter.get(name, 0) + 1

    skin_freq = pd.DataFrame(
        [{"skin_name": k, "freq": v} for k, v in skin_counter.items()]
    ).sort_values("freq", ascending=False)

    # 简单性价比：按同规模内价格分位 + 检测到皮肤数
    df["price_pct_in_size"] = df.groupby("account_size")["price"].rank(pct=True, ascending=True)
    df["skin_pct_in_size"] = df.groupby("account_size")["skin_count_detected"].rank(pct=True, ascending=True)

    # 越便宜越好，所以价格项用 (1 - pct)
    df["simple_value_score"] = 0.6 * (1 - df["price_pct_in_size"].fillna(0.5)) + 0.4 * df["skin_pct_in_size"].fillna(0.5)

    top_cut = df["simple_value_score"].quantile(0.9) if len(df) >= 10 else df["simple_value_score"].min()
    top10 = df[df["simple_value_score"] >= top_cut].sort_values("simple_value_score", ascending=False)

    # 输出
    outdir.mkdir(parents=True, exist_ok=True)

    Path(outdir / "market_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    df.to_csv(outdir / "all_current_listings_analysis.csv", index=False, encoding="utf-8-sig")
    size_dist.to_csv(outdir / "size_distribution.csv", index=False, encoding="utf-8-sig")
    skin_freq.to_csv(outdir / "skin_frequency.csv", index=False, encoding="utf-8-sig")
    top10.to_csv(outdir / "top10_percent_value_accounts.csv", index=False, encoding="utf-8-sig")

    print("[OK] market_summary.json")
    print("[OK] all_current_listings_analysis.csv")
    print("[OK] size_distribution.csv")
    print("[OK] skin_frequency.csv")
    print("[OK] top10_percent_value_accounts.csv")


# =========================
# 5. 主程序
# =========================

def main():
    raw_dir = Path("data/raw")
    outdir = Path("data/analysis")

    official_cards = load_json(raw_dir / "official_listing_cards.json") if (raw_dir / "official_listing_cards.json").exists() else []
    official_details = load_json(raw_dir / "official_listing_details.json") if (raw_dir / "official_listing_details.json").exists() else []

    oppo_cards = load_json(raw_dir / "oppo_listing_cards.json") if (raw_dir / "oppo_listing_cards.json").exists() else []
    oppo_details = load_json(raw_dir / "oppo_listing_details.json") if (raw_dir / "oppo_listing_details.json").exists() else []

    df_official = extract_listing_table(official_cards, official_details)
    df_oppo = extract_listing_table(oppo_cards, oppo_details)

    df = pd.concat([df_official, df_oppo], ignore_index=True)
    analyze_market(df, outdir)


if __name__ == "__main__":
    main()