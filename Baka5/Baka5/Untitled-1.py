import requests
import random
import time
import json
import os

list_url = 'https://id5-oppo.cbg.163.com/cgi-bin/recommend.py?client_type=h5&act=recommd_by_role'

def safe_filename(name):
    bad = '\\/:*?"<>|'
    for ch in bad:
        name = name.replace(ch, '_')
    return name

def fetch_page(page, minp, maxp, headers):
    data = {
        "search_type": "role",
        "count": "15",
        "game_channel": "oppo",
        "view_loc": "search_cond",
        "isTrusted": "true",
        "gameChannelName": "oppo",
        "price_min": str(minp),
        "price_max": str(maxp),
        "conds_labels": '["100~10000"]',
        "order_by": "price DESC",
        "page": str(page),
        "exter": "direct"
    }

    resp = requests.post(list_url, data=data, headers=headers, timeout=15)
    print(f"[page={page}] HTTP状态码: {resp.status_code}")

    try:
        j = resp.json()
    except Exception:
        print("返回不是JSON：")
        print(resp.text[:500])
        raise

    if 'pager' not in j:
        print("返回JSON里没有 pager：")
        print(json.dumps(j, ensure_ascii=False, indent=2)[:2000])
        raise KeyError("返回结果里没有 pager")

    return j

minp = int(float(input('输入价格下限: ')) * 100)
maxp = int(float(input('输入价格上限: ')) * 100)

headers = {
    "User-Agent": "Mozilla/5.0",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Referer": "https://id5-oppo.cbg.163.com/",
}

all_items = []
os.makedirs('out', exist_ok=True)

# 第1页
resp = fetch_page(1, minp, maxp, headers)

total_pages = resp['pager']['total_pages']
print('第 1 页 / 共 %d 页' % total_pages)

for r in resp.get('result', []):
    name = r.get('format_equip_name', '未知名称')
    price = r.get('price', 0) / 100
    sn = r.get('game_ordersn', '')
    all_items.append((sn, name, price))
    print('  - %s (¥%.2f): %s' % (name, price, sn))

debug = False
if debug:
    total_pages = min(total_pages, 2)

# 后续页
for i in range(2, total_pages + 1):
    try:
        resp = fetch_page(i, minp, maxp, headers)
    except Exception as e:
        print(f"第 {i} 页获取失败: {e}")
        continue

    print('第 %d 页 / 共 %d 页' % (i, total_pages))
    for r in resp.get('result', []):
        name = r.get('format_equip_name', '未知名称')
        price = r.get('price', 0) / 100
        sn = r.get('game_ordersn', '')
        all_items.append((sn, name, price))
        print('  - %s (¥%.2f): %s' % (name, price, sn))

    time.sleep(random.randrange(2, 5))

# 保存订单号
with open('sns.txt', 'w', encoding='utf-8') as f:
    for sn, name, price in all_items:
        f.write(sn + '\n')

print('Half done! 得到了 %d 条~' % len(all_items))

# 抓详情
for sn, name, price in all_items:
    try:
        resp = requests.get(
            f'https://cbg-other-desc.res.netease.com/id5/static/equipdesc/{sn}.json',
            headers=headers,
            timeout=15
        )
        data = resp.json()

        if 'equip_desc' not in data:
            print(f'详情缺少 equip_desc: {sn}')
            print(json.dumps(data, ensure_ascii=False)[:500])
            continue

        detail = json.loads(data['equip_desc'])

        out_data = {
            'detail': detail,
            'name': name,
            'sn': sn,
            'price': price
        }

        fname = safe_filename(name)
        with open(f'./out/{fname}.json', 'w', encoding='utf-8') as f:
            json.dump(out_data, f, ensure_ascii=False, indent=2)

        print('Got: ' + name)

    except Exception as e:
        print(f'抓取详情失败 {sn}: {e}')

    time.sleep(random.randrange(2, 5))