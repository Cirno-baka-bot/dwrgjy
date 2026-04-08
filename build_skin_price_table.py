import os
import json
import csv

# ========= 你只需要改这里 =========
OUT_DIR = r"D:\dwrgjy\Baka5\Baka5\out"
OUTPUT_CSV = r"D:\dwrgjy\skin_price_wide_table.csv"
# =================================


def extract_skin_ids(data: dict) -> list[int]:
    """
    从单个账号 JSON 中提取所有皮肤 ID
    这里只取 detail.hero_info[*].cloth_lst
    """
    skin_ids = []
    hero_info = data.get("detail", {}).get("hero_info", [])

    for hero in hero_info:
        cloth_lst = hero.get("cloth_lst", [])
        for cloth_id in cloth_lst:
            if isinstance(cloth_id, int):
                skin_ids.append(cloth_id)
            else:
                try:
                    skin_ids.append(int(cloth_id))
                except Exception:
                    pass

    # 去重 + 排序，避免重复皮肤、方便统计
    skin_ids = sorted(set(skin_ids))
    return skin_ids


def main():
    if not os.path.exists(OUT_DIR):
        raise FileNotFoundError(f"找不到文件夹: {OUT_DIR}")

    rows = []
    max_skin_count = 0
    bad_files = []

    json_files = [f for f in os.listdir(OUT_DIR) if f.lower().endswith(".json")]
    print(f"找到 {len(json_files)} 个 json 文件")

    for filename in json_files:
        path = os.path.join(OUT_DIR, filename)

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            account_name = data.get("name", "")
            price = data.get("price", "")
            skin_ids = extract_skin_ids(data)

            max_skin_count = max(max_skin_count, len(skin_ids))

            rows.append({
                "账号名字": account_name,
                "出售价格": price,
                "皮肤列表": skin_ids
            })

        except Exception as e:
            bad_files.append((filename, str(e)))

    # 构造表头
    headers = ["账号名字", "出售价格"] + [f"皮肤{i}" for i in range(1, max_skin_count + 1)]

    # 写出 CSV
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(headers)

        for row in rows:
            skin_list = row["皮肤列表"]
            padded_skin_list = skin_list + [""] * (max_skin_count - len(skin_list))

            writer.writerow([
                row["账号名字"],
                row["出售价格"],
                *padded_skin_list
            ])

    print(f"已输出 CSV: {OUTPUT_CSV}")
    print(f"成功处理账号数: {len(rows)}")
    print(f"最大皮肤列数: {max_skin_count}")

    if bad_files:
        print("\n以下文件处理失败：")
        for fn, err in bad_files:
            print(f"  - {fn}: {err}")


if __name__ == "__main__":
    main()