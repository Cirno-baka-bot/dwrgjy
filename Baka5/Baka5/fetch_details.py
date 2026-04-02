import requests
import json

sns = []
with open('sns.txt', 'r') as f:
	for l in f.readlines():
		if len(l) <= 1:
			continue
		sns.append(l[:-1])

for sn in sns:
	resp = requests.get(f'https://cbg-other-desc.res.netease.com/id5/static/equipdesc/{sn}.json')
	resp = resp.json()
	resp = resp['equip_desc']
	resp = json.loads(resp)
	resp = json.dumps(resp, ensure_ascii=False)
	with open(f'./out/{sn}.json', 'w', encoding='utf-8') as f:
		f.write(resp)
	print('Got: ' + sn)
