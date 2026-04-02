import requests
import random
import time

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
	all.append(sn)
	print('  - %s (¥%.2f): %s'%(name, price, sn))

for i in range(2, pages + 1):
	resp = requests.post(list_url, data=f'search_type=role&count=15&game_channel=oppo&view_loc=search_cond&isTrusted=true&gameChannelName=oppo&price_min={minp}&price_max={maxp}&conds_labels=%5B%22100~10000%22%5D&order_by=price+DESC&page={i}&exter=direct')
	resp = resp.json()
	
	pages = resp['pager']['total_pages']
	print('第 %d 页 / 共 %d 页'%(i, pages))
	for r in resp['result']:
		name = r['format_equip_name']
		price = r['price'] / 100
		sn = r['game_ordersn']
		all.append(sn)
		print('  - %s (¥%.2f): %s'%(name, price, sn))
		
	time.sleep(random.randrange(2, 5))
	

with open('sns.txt', 'w') as f:
	for r in all:
		f.write(r)
		f.write('\n')

print('All Done! 得到了 %d 条~')
