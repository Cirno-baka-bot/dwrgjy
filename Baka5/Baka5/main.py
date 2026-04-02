import requests
import random
import time
import json

list_url = 'https://id5-oppo.cbg.163.com/cgi-bin/recommend.py?client_type=h5&act=recommd_by_role'

minp = int(float(input('输入价格下限: ')) * 100)
maxp = int(float(input('输入价格上限: ')) * 100)

all = []
resp = requests.post(list_url, data=f'search_type=role&count=15&game_channel=oppo&view_loc=search_cond&isTrusted=true&gameChannelName=oppo&price_min={minp}&price_max={maxp}&conds_labels=%5B%22100~10000%22%5D&order_by=price+DESC&page=1&exter=direct')
resp = resp.json()

pages = resp['pager']['total_pages']
print('第 1 页 / 共 %d 页'%pages)
for r in resp['result']:
	name = r['format_equip_name']
	price = r['price'] / 100
	sn = r['game_ordersn']
	all.append((sn, name, price))
	print('  - %s (¥%.2f): %s'%(name, price, sn))

debug = False
if debug:
	pages = 2

for i in range(2, pages + 1):
	resp = requests.post(list_url, data=f'search_type=role&count=15&game_channel=oppo&view_loc=search_cond&isTrusted=true&gameChannelName=oppo&price_min={minp}&price_max={maxp}&conds_labels=%5B%22100~10000%22%5D&order_by=price+DESC&page={i}&exter=direct')
	resp = resp.json()
	
	pages = resp['pager']['total_pages']
	print('第 %d 页 / 共 %d 页'%(i, pages))
	for r in resp['result']:
		name = r['format_equip_name']
		price = r['price'] / 100
		sn = r['game_ordersn']
		all.append((sn, name, price))
		print('  - %s (¥%.2f): %s'%(name, price, sn))
		
	time.sleep(random.randrange(2, 5))
	

with open('sns.txt', 'w') as f:
	for r in all:
		f.write(r[0])
		f.write('\n')

print('Half done! 得到了 %d 条~'%len(all))

for sn in all:
	resp = requests.get(f'https://cbg-other-desc.res.netease.com/id5/static/equipdesc/{sn[0]}.json')
	resp = resp.json()
	resp = resp['equip_desc']
	resp = json.loads(resp)
	resp = {'detail': resp, 'name': sn[1], 'sn': sn[0], 'price': sn[2]}
	resp = json.dumps(resp, ensure_ascii=False)
	with open(f'./out/{sn[1]}.json', 'w', encoding='utf-8') as f:
		f.write(resp)
	print('Got: ' + sn[1])
	time.sleep(random.randrange(2, 5))

