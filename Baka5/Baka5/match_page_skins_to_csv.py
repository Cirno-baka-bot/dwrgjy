import requests

url = input("输入藏宝阁账号URL: ").strip()

headers = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/135.0.0.0 Safari/537.36"
    ),
    "Referer": "https://id5-oppo.cbg.163.com/",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

resp = requests.get(url, headers=headers, timeout=30)
resp.raise_for_status()

with open("full_page.html", "w", encoding="utf-8") as f:
    f.write(resp.text)

print("已保存 full_page.html")
print("长度:", len(resp.text))