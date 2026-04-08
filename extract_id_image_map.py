import re
import csv

INPUT_FILE = "skins.txt"
OUTPUT_CSV = "id_image_map.csv"

with open(INPUT_FILE, "r", encoding="utf-8") as f:
    text = f.read()

# 只抓 cloth 区域里的皮肤条目
pattern = re.compile(
    r'"(\d+)"\s*:\s*\{[^{}]*?'
    r'"icon_path"\s*:\s*"ui/dm65ui/res/image/skin/([^"]+?\.png)"[^{}]*?'
    r'"id"\s*:\s*(\d+)'
    r'[^{}]*?"name"\s*:\s*"([^"]*)"'
    r'[^{}]*?"role_id"\s*:\s*(\d+)',
    re.S
)

rows = []
for m in pattern.finditer(text):
    key_id = int(m.group(1))
    image_key = m.group(2)
    cloth_id = int(m.group(3))
    skin_name_unicode = m.group(4)
    role_id = int(m.group(5))

    # 只保留 key 和 id 一致的正常皮肤记录
    if key_id != cloth_id:
        continue

    try:
        skin_name = bytes(skin_name_unicode, "utf-8").decode("unicode_escape")
    except Exception:
        skin_name = skin_name_unicode

    rows.append({
        "cloth_id": cloth_id,
        "image_key": image_key,
        "skin_name_config": skin_name,
        "role_id": role_id
    })

# 去重
seen = set()
unique_rows = []
for r in rows:
    k = (r["cloth_id"], r["image_key"])
    if k not in seen:
        seen.add(k)
        unique_rows.append(r)

unique_rows.sort(key=lambda x: x["cloth_id"])

with open(OUTPUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=["cloth_id", "image_key", "skin_name_config", "role_id"]
    )
    writer.writeheader()
    writer.writerows(unique_rows)

print(f"已输出: {OUTPUT_CSV}")
print(f"条数: {len(unique_rows)}")