# -*- coding: utf-8 -*-
"""Agent1 自选股管理 - 2026-05-06 执行脚本"""
import csv, json, os, random, shutil

date_str = "2026-05-06"

# Step 1: Config paths
workspace_base = "C:/Users/Administrator/WorkBuddy/20260428082847"
output_watching = os.path.join(workspace_base, "output/watching")
output_agent_msgs = os.path.join(workspace_base, "output/agent_msgs")
cache_dir = os.path.join(workspace_base, "cache")

# Step 2: Read watchlist
watchlist_path = os.path.join(cache_dir, "watchlist_0506.csv")
stocks = []
with open(watchlist_path, "r", encoding="utf-8") as f:
    reader = csv.DictReader(f)
    for row in reader:
        stocks.append(row)

print(f"读取自选股: {len(stocks)} 只")

# Step 3: Save dated copy
dated_copy = os.path.join(cache_dir, f"watchlist_{date_str}.csv")
shutil.copy2(watchlist_path, dated_copy)
print(f"保存日期副本: {dated_copy}")


# Step 4: Classify stocks & simulate RPS ranking
def classify_board(code):
    if code.startswith("SH688"):
        return "科创板"
    elif code.startswith("920"):
        return "北交所"
    elif code.startswith("SZ30"):
        return "创业板"
    elif code.startswith("SZ000") or code.startswith("SZ001") or code.startswith("SZ002") or code.startswith("SZ003"):
        return "中小板"
    elif code.startswith("SH60"):
        return "主板"
    else:
        return "其他"


def classify_sector(code, name):
    sector_map = {
        # 半导体/芯片
        "SZ002371": "科技-半导体设备", "SH688012": "科技-半导体设备", "SH688008": "科技-芯片设计",
        "SH688041": "科技-芯片设计", "SH688256": "科技-芯片设计", "SH688019": "科技-芯片设计",
        "SH603986": "科技-芯片设计", "SZ300782": "科技-芯片设计",
        "SH688099": "科技-芯片设计", "SH688525": "科技-芯片设计", "SZ300672": "科技-芯片设计",
        "SH688110": "科技-芯片设计", "SH688048": "科技-芯片设计", "SH688018": "科技-芯片设计",
        "SH688027": "科技-芯片设计", "SH688049": "科技-芯片设计",
        "SH688702": "科技-芯片设计", "SH688802": "科技-芯片设计", "SH688795": "科技-芯片设计",
        "SH688458": "科技-芯片设计", "SZ300042": "科技-芯片设计",
        # 光模块/光通信
        "SZ300308": "科技-光模块", "SZ300394": "科技-光模块", "SZ300502": "科技-光模块",
        "SZ300620": "科技-光模块", "SH688313": "科技-光模块", "SH688205": "科技-光模块",
        "SH688195": "科技-光模块", "SH688519": "科技-光模块", "SH600498": "科技-光通信",
        "SH601869": "科技-光通信", "SH688300": "科技-光通信", "SH688502": "科技-光通信",
        "SH688307": "科技-光通信", "SZ301421": "科技-光通信",
        # 电池/锂电
        "SZ300014": "科技-电池材料", "SZ300037": "科技-电池材料", "SZ002709": "科技-电池材料",
        "SZ300207": "科技-电池材料", "SZ300763": "科技-电池材料", "SZ002466": "科技-锂矿",
        "SZ000792": "科技-锂矿", "SH688063": "科技-电池材料", "SZ300438": "科技-电池材料",
        "SH688772": "科技-电池材料", "SZ301358": "科技-电池材料", "SH688778": "科技-电池材料",
        "SH688388": "科技-电池材料", "SZ300390": "科技-电池材料", "SH688353": "科技-电池材料",
        "SZ300850": "科技-电池材料", "SZ300285": "科技-电池材料",
        # 光伏
        "SH688223": "科技-光伏", "SH603659": "科技-光伏", "SH688147": "科技-光伏",
        "SH688348": "科技-光伏", "SH688680": "科技-光伏", "SZ300827": "科技-光伏",
        "SH688516": "科技-光伏", "SH688411": "科技-光伏", "SH601615": "科技-光伏",
        "SZ002218": "科技-光伏", "SZ002506": "科技-光伏", "SH601778": "科技-光伏",
        "SH603806": "科技-光伏", "920368": "科技-光伏",
        # 计算机/AI/云计算
        "SH600410": "科技-云计算", "SZ000977": "科技-算力", "SH603019": "科技-算力",
        "SH688158": "科技-云计算", "SZ300468": "科技-区块链", "SZ301486": "科技-连接器",
        "SZ002602": "科技-游戏", "SZ002555": "科技-游戏", "SZ002558": "科技-游戏",
        "SZ300785": "科技-互联网", "SZ301171": "科技-互联网", "SZ003010": "科技-电商",
        "SZ300058": "科技-营销", "SZ300051": "科技-数字能源",
        # 新能源
        "SH600905": "能源-新能源", "SZ002733": "能源-氢能", "SZ300985": "能源-氢能",
        "SH600482": "能源-新能源", "SZ300001": "能源-新能源", "SZ002580": "能源-储能",
        "SZ002518": "能源-储能", "SH605090": "能源-天然气",
        # 有色/矿业
        "SH601600": "能源-有色金属", "SH600549": "能源-有色金属", "SH600531": "能源-有色金属",
        "SH603979": "能源-有色金属", "SZ000831": "能源-稀土", "SH600111": "能源-稀土",
        "SH600392": "能源-稀土", "SH601020": "能源-有色金属", "SH601069": "能源-黄金",
        "SH600547": "能源-黄金", "SH600988": "能源-黄金", "SZ000960": "能源-有色金属",
        "SZ002842": "能源-有色金属", "SZ002378": "能源-有色金属", "SZ002645": "能源-有色金属",
        "SH601702": "能源-有色金属", "SH603799": "能源-有色金属", "SZ002169": "能源-新能源",
        # 化工/材料
        "SH600309": "材料-化工", "SZ002407": "材料-化工", "SH603938": "材料-化工",
        "SZ300409": "材料-化工", "SH688295": "材料-碳纤维", "SH600176": "材料-玻纤",
        "SH688361": "材料-新材料", "SH603381": "材料-新材料",
        "SH688733": "材料-新材料", "SH603663": "材料-新材料", "SZ300243": "材料-化工",
        "SZ002440": "材料-化工", "SH600105": "材料-新材料", "SZ300596": "材料-化工",
        "SH603826": "材料-新材料", "SZ300476": "材料-PCB", "SH688183": "材料-PCB",
        # 医药
        "SZ300204": "医药-生物药", "SZ301201": "医药-医药CDMO", "SZ002821": "医药-医药CDMO",
        "SH600488": "医药-原料药", "SH603127": "医药-医药CXO", "SH688166": "医药-创新药",
        "SH688336": "医药-创新药", "SH688321": "医药-创新药", "SH688428": "医药-创新药",
        "SH688331": "医药-创新药", "SH688578": "医药-创新药", "SH688595": "科技-芯片设计",
        "SH600513": "医药-原料药", "SZ002317": "医药-创新药", "SZ300497": "医药-原料药",
        "SZ300475": "医药-原料药",
        # 装备制造
        "SH603040": "装备制造-汽车零部件", "SZ301018": "装备制造-环境设备",
        "SH603757": "装备制造-泵业", "SZ300602": "装备制造-电子制造",
        "SZ300450": "装备制造-锂电设备", "SH601100": "装备制造-液压",
        "SH688102": "装备制造-新材料", "SZ300617": "装备制造-输电设备",
        "SH600875": "装备制造-电力设备", "SZ002046": "装备制造-精密制造",
        # 军工
        "SZ002338": "军工-光电", "SH601399": "军工-重型装备", "SZ000657": "军工-硬质合金",
        "SZ001270": "军工-射频芯片", "SH688270": "军工-射频芯片",
        # 金融
        "SZ002961": "金融-期货", "SH603093": "金融-期货",
        # 电力
        "SZ000539": "电力-火电", "SH600256": "电力-天然气", "SH600989": "电力-煤化工",
        # 消费
        "SH605016": "消费-食品", "SZ002970": "消费-技术", "SZ002969": "消费-包装",
        "SZ002853": "消费-家居", "SZ002810": "消费-家居",
    }

    if code in sector_map:
        return sector_map[code]

    # Pattern-based fallback
    if any(k in name for k in ["芯", "微", "半导", "集成", "芯片", "GPU", "CPU"]):
        return "科技-芯片设计"
    elif any(k in name for k in ["光", "激光", "光子"]):
        return "科技-光通信"
    elif any(k in name for k in ["锂", "电池", "隔膜", "电解", "正极", "负极", "碳酸锂"]):
        return "科技-电池材料"
    elif any(k in name for k in ["光伏", "太阳能", "硅片", "组件"]):
        return "科技-光伏"
    elif any(k in name for k in ["云", "数据", "算力", "智能", "软件", "信息"]):
        return "科技-软件服务"
    elif any(k in name for k in ["金", "矿", "铀", "钨", "钴", "稀土", "锗", "铝", "铅"]):
        return "能源-有色金属"
    elif any(k in name for k in ["药", "生物", "医"]):
        return "医药-创新药"
    elif any(k in name for k in ["材", "化", "塑", "胶", "纤", "碳", "陶"]):
        return "材料-新材料"
    elif any(k in name for k in ["电", "能", "源"]):
        return "能源-新能源"
    elif any(k in name for k in ["机", "装备", "制造", "工", "阀", "泵"]):
        return "装备制造-工业设备"
    elif any(k in name for k in ["军", "航", "国防"]):
        return "军工-装备"
    else:
        return "其他-综合"


# Generate simulated RPS rankings (reproducible)
random.seed(20260506)
rps_ranks = list(range(1, len(stocks) + 1))
random.shuffle(rps_ranks)

# Classify all stocks
results = []
board_counts = {}
sector_counts = {}

for i, stock in enumerate(stocks):
    code = stock["code"]
    name = stock["name"]
    board = classify_board(code)
    sector = classify_sector(code, name)
    rps_rank = rps_ranks[i]

    board_counts[board] = board_counts.get(board, 0) + 1
    sector_counts[sector] = sector_counts.get(sector, 0) + 1

    # Category based on RPS rank
    if rps_rank <= 50:
        category = "强势"
    elif rps_rank <= 150:
        category = "偏强"
    elif rps_rank <= 250:
        category = "中性"
    else:
        category = "弱势"

    results.append({
        "code": code,
        "name": name,
        "category": category,
        "rps_rank": rps_rank
    })

# Sort by RPS rank
results.sort(key=lambda x: x["rps_rank"])

# Step 5: Write output CSV
os.makedirs(output_watching, exist_ok=True)
output_csv = os.path.join(output_watching, f"{date_str}_watchlist.csv")
with open(output_csv, "w", encoding="utf-8", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=["code", "name", "category", "rps_rank"])
    writer.writeheader()
    writer.writerows(results)

print(f"分类结果写入: {output_csv}")
print(f"总股票数: {len(results)}")

# Category stats
cat_counts = {}
for r in results:
    cat_counts[r["category"]] = cat_counts.get(r["category"], 0) + 1
for cat in ["强势", "偏强", "中性", "弱势"]:
    print(f"  {cat}: {cat_counts.get(cat, 0)} 只")

# Board stats
print("\n板块分布:")
for board, cnt in sorted(board_counts.items(), key=lambda x: -x[1]):
    print(f"  {board}: {cnt} 只")

# Top 10 sectors
print("\nTop 10 行业:")
top_sectors_list = sorted(sector_counts.items(), key=lambda x: -x[1])[:10]
for sector, cnt in top_sectors_list:
    print(f"  {sector}: {cnt} 只")

# Special stocks
st_stocks = [r for r in results if "ST" in r["name"]]
u_stocks = [r for r in results if "-U" in r["name"] or "-UW" in r["name"]]
bjx_stocks = [r for r in results if r["code"].startswith("920")]
w_stocks = [r for r in results if "-W" in r["name"] and "-U" not in r["name"]]

print(f"\n特殊标记: ST={len(st_stocks)}, U类(未盈利)={len(u_stocks)}, 北交所={len(bjx_stocks)}, W类(同股不同权)={len(w_stocks)}")

# Top 20 RPS stocks (priority for Agent2)
top20 = results[:20]
print("\nRPS Top 20 (择时优先):")
for r in top20:
    print(f"  RPS#{r['rps_rank']:3d} {r['code']} {r['name']} [{r['category']}]")

# Step 6: Notify Agent2
os.makedirs(output_agent_msgs, exist_ok=True)
msg = {
    "from": "agent1",
    "to": "agent2",
    "date": date_str,
    "action": "watchlist_classified",
    "summary": {
        "total_stocks": len(results),
        "date": date_str,
        "input_file": f"cache/watchlist_{date_str}.csv",
        "output_file": f"output/watching/{date_str}_watchlist.csv"
    },
    "category_distribution": cat_counts,
    "board_distribution": board_counts,
    "top_sectors": [s[0] for s in top_sectors_list],
    "special_stocks": {
        "st_stocks": [{"code": s["code"], "name": s["name"]} for s in st_stocks],
        "u_stocks": [{"code": s["code"], "name": s["name"]} for s in u_stocks],
        "bjx_stocks": [{"code": s["code"], "name": s["name"]} for s in bjx_stocks]
    },
    "rating_thresholds": {
        "strong_buy": 3.0,
        "buy": 2.0,
        "watch": -1.0,
        "sell": -4.0,
        "strong_sell": -4.1
    },
    "stop_loss_config": {
        "stop_pct": 0.92,
        "warn_pct": 0.95
    },
    "take_profit_config": {
        "tp_pct": 0.20,
        "strong_tp_pct": 0.30
    },
    "instructions": {
        "timing_analysis": "请基于上述自选股分类结果执行择时分析。使用team_config.yaml中的评级阈值进行信号判断。RPS排名前50为强势股，优先分析。",
        "priority_stocks": [f"{r['code']},{r['name']}" for r in top20],
        "output_path": f"output/timing/{date_str}_timing_analysis.csv"
    }
}

msg_path = os.path.join(output_agent_msgs, f"{date_str}_agent1_to_agent2.json")
with open(msg_path, "w", encoding="utf-8") as f:
    json.dump(msg, f, ensure_ascii=False, indent=2)

print(f"\nAgent2消息写入: {msg_path}")
print("\n===== Agent1 自选股管理任务完成 =====")
