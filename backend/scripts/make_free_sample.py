"""生成自由分析模式的示例数据（虚构的连锁药店销售记录，仅用于演示）。
用法：python scripts/make_free_sample.py（在 backend 目录下）"""
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

random.seed(2024)
OUT = Path(__file__).resolve().parent.parent / "data" / "free_sample"
OUT.mkdir(parents=True, exist_ok=True)

stores = {"西安": ["钟楼店", "高新店", "曲江店"], "宝鸡": ["渭滨店", "金台店"], "咸阳": ["秦都店", "渭城店"], "汉中": ["汉台店"], "延安": ["宝塔店"]}
cats = {"处方药": (60, 0.62), "非处方药": (35, 0.55), "医疗器械": (120, 0.68), "保健品": (90, 0.45), "中药饮片": (45, 0.58)}
season = [1.25, 1.1, 1.0, 0.95, 0.9, 0.88, 0.92, 0.95, 1.0, 1.05, 1.15, 1.3]
rows = []
d0 = date(2024, 1, 1)
for k in range(366):
    d = d0 + timedelta(days=k)
    for city, ss in stores.items():
        for st in ss:
            for cat, (price, cost_r) in cats.items():
                if random.random() < 0.55:
                    continue
                qty = max(1, int(random.gauss(18, 6) * season[d.month - 1] * (1.4 if city == "西安" else 1)))
                p = round(price * random.uniform(0.85, 1.15), 2)
                amt = round(qty * p, 2)
                rows.append([d.strftime("%Y-%m-%d"), f"{d.month}月", city, st, cat, qty, amt, round(amt * cost_r * random.uniform(0.95, 1.05), 2)])
df = pd.DataFrame(rows, columns=["日期", "月份", "城市", "门店", "品类", "销量", "销售额", "成本"])
df.to_excel(OUT / "示例_连锁药店2024年销售记录.xlsx", index=False)
print(len(df), "行 →", OUT)
