import os
import json
import pandas as pd

# =========================
# 基础路径
# =========================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE_DIR, "out")

CLOTH_CSV = os.path.join(BASE_DIR, "all_account_cloths.csv")
SUMMARY_CSV = os.path.join(BASE_DIR, "all_account_summary.csv")

# =========================
# 收集数据
# =========================
cloth_rows = []
summary_rows = []
bad_files = []

if not os.path.exists(OUT_DIR):
    raise FileNotFoundError(f"找不到 out 文件夹：{OUT_DIR}")

json_files = [f for f in os.listdir(OUT_DIR) if f.lower().endswith(".json")]
print(f"找到 {len(json_files)} 个 json 文件")

for filename in json_files:
    path = os.path.join(OUT_DIR, filename)

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # -------- 顶层信息 --------
        sn = data.get("sn", "")
        name = data.get("name", "")
        price = data.get("price", None)
        detail = data.get("detail", {})

        # 有些文件可能名字字段在 detail.nickname 里
        if not name:
            name = detail.get("nickname", "")

        hero_info = detail.get("hero_info", [])
        appendage_lst = detail.get("appendage_lst", [])
        face_frame_lst = detail.get("face_frame_lst", [])
        decoration_lst = detail.get("decoration_lst", [])
        detective_cloth_lst = detail.get("detective_cloth_lst", [])
        face_id_lst = detail.get("face_id_lst", [])

        hall_score = detail.get("hall_score", None)
        sum_exp_grade = detail.get("sum_exp_grade", None)
        sum_exp_score = detail.get("sum_exp_score", None)
        specific_action_cnt = detail.get("specific_action_cnt", None)
        logout_time_str = detail.get("logout_time_str", "")

        # -------- 皮肤展开 --------
        skin_cnt = 0
        hero_cnt = 0
        owned_hero_cnt = 0

        for hero in hero_info:
            hero_id = hero.get("id", None)
            has_hero = hero.get("has_hero", False)
            cloth_lst = hero.get("cloth_lst", [])

            hero_cnt += 1
            if has_hero:
                owned_hero_cnt += 1

            for cloth_id in cloth_lst:
                cloth_rows.append({
                    "sn": sn,
                    "name": name,
                    "price": price,
                    "hero_id": hero_id,
                    "has_hero": has_hero,
                    "cloth_id": cloth_id,
                    "source_file": filename
                })
                skin_cnt += 1

        # -------- 汇总信息 --------
        summary_rows.append({
            "sn": sn,
            "name": name,
            "price": price,
            "source_file": filename,
            "hero_cnt": hero_cnt,
            "owned_hero_cnt": owned_hero_cnt,
            "skin_cnt": skin_cnt,
            "appendage_cnt": len(appendage_lst),
            "face_frame_cnt": len(face_frame_lst),
            "decoration_cnt": len(decoration_lst),
            "detective_cloth_cnt": len(detective_cloth_lst),
            "face_id_cnt": len(face_id_lst),
            "hall_score": hall_score,
            "sum_exp_grade": sum_exp_grade,
            "sum_exp_score": sum_exp_score,
            "specific_action_cnt": specific_action_cnt,
            "logout_time_str": logout_time_str
        })

    except Exception as e:
        bad_files.append((filename, str(e)))
        print(f"处理失败: {filename} -> {e}")

# =========================
# 输出 CSV
# =========================
cloth_df = pd.DataFrame(cloth_rows)
summary_df = pd.DataFrame(summary_rows)

# 去重，防止重复文件或重复记录
if not cloth_df.empty:
    cloth_df = cloth_df.drop_duplicates(subset=["sn", "hero_id", "cloth_id"])

if not summary_df.empty:
    summary_df = summary_df.drop_duplicates(subset=["sn"])

cloth_df.to_csv(CLOTH_CSV, index=False, encoding="utf-8-sig")
summary_df.to_csv(SUMMARY_CSV, index=False, encoding="utf-8-sig")

print("\n处理完成")
print(f"皮肤明细表已保存：{CLOTH_CSV}")
print(f"账号汇总表已保存：{SUMMARY_CSV}")
print(f"成功处理账号数：{len(summary_df)}")
print(f"皮肤记录数：{len(cloth_df)}")

if bad_files:
    print("\n以下文件处理失败：")
    for fn, err in bad_files:
        print(f"  - {fn}: {err}")