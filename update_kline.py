#!/usr/bin/env python3
"""
批量更新K线数据：将 cache/kline 中所有CSV从5月29日扩展到6月11日
数据源：东方财富 (不复权)
"""
import os, json, time, urllib.request, pandas as pd

KLINE_DIR = 'c:/Users/Administrator/WorkBuddy/20260428082847/cache/kline'
START_UPDATE = '20260528'  # 从5月28日开始查（有重叠确保不遗漏）
END_UPDATE = '20260613'

def get_secid(code):
    """获取东方财富secid"""
    c6 = str(code).zfill(6)
    prefix = '1' if c6.startswith(('6', '5')) else '0'
    return f'{prefix}.{c6}'

def fetch_eastmoney(code):
    """从东方财富获取日K线（不复权）"""
    secid = get_secid(code)
    url = (f'http://push2his.eastmoney.com/api/qt/stock/kline/get?'
           f'secid={secid}&fields1=f1&fields2=f51,f52,f53,f54,f55,f56&'
           f'klt=101&fqt=0&beg={START_UPDATE}&end={END_UPDATE}')
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        klines = data.get('data', {}).get('klines', [])
        rows = []
        for line in klines:
            parts = line.split(',')
            if len(parts) >= 6:
                rows.append({
                    '日期': parts[0],
                    '开盘': float(parts[1]),
                    '最高': float(parts[3]),
                    '最低': float(parts[4]),
                    '收盘': float(parts[2]),
                    '成交量': float(parts[5]),
                })
        return rows
    except Exception as e:
        return None

def update_csv(filepath, new_rows):
    """将新行追加到CSV（去重、排序）"""
    try:
        df = pd.read_csv(filepath)
    except:
        print(f"  ⚠️ 无法读取 {filepath}")
        return 0
    
    if not new_rows:
        return 0
    
    df_new = pd.DataFrame(new_rows)
    df_new['日期'] = pd.to_datetime(df_new['日期'])
    df['日期'] = pd.to_datetime(df['日期'])
    
    last_date = df['日期'].max()
    
    # 只取新日期
    new_only = df_new[df_new['日期'] > last_date]
    if len(new_only) == 0:
        return 0
    
    # 补充缺失列（保持原CSV格式）
    for col in df.columns:
        if col not in new_only.columns:
            new_only[col] = None
    
    # 保持列顺序
    new_only = new_only[df.columns]
    
    df_combined = pd.concat([df, new_only], ignore_index=True)
    df_combined = df_combined.sort_values('日期').drop_duplicates(subset=['日期'], keep='last')
    
    df_combined.to_csv(filepath, index=False, encoding='utf-8')
    return len(new_only)

def main():
    csv_files = sorted([f for f in os.listdir(KLINE_DIR) if f.endswith('.csv')])
    total = len(csv_files)
    updated = 0
    new_days_total = 0
    errors = 0
    
    print(f"开始更新 {total} 只股票的K线数据...")
    print(f"日期范围: {START_UPDATE} ~ {END_UPDATE}")
    print()
    
    for i, fname in enumerate(csv_files):
        code = fname.replace('.csv', '')
        filepath = os.path.join(KLINE_DIR, fname)
        
        try:
            new_rows = fetch_eastmoney(code)
            if new_rows is None:
                errors += 1
                if errors <= 5:
                    print(f"  [{i+1}/{total}] {code} ❌ 获取失败")
                continue
            
            n = update_csv(filepath, new_rows)
            if n > 0:
                updated += 1
                new_days_total += n
                if updated <= 5 or updated % 50 == 0:
                    print(f"  [{i+1}/{total}] {code} ✅ +{n}天 (最新: {new_rows[-1]['日期']})")
        except Exception as e:
            errors += 1
            if errors <= 3:
                print(f"  [{i+1}/{total}] {code} ❌ {e}")
        
        # 速率控制
        if (i + 1) % 20 == 0:
            time.sleep(0.3)
    
    print(f"\n{'='*50}")
    print(f"更新完成: {updated}/{total} 只股票获得新数据")
    print(f"新增数据: {new_days_total} 行")
    print(f"错误: {errors}")
    
    # 检查典型股票的日期范围
    print(f"\n抽样检查:")
    for fname in ['000021.csv', '600673.csv', '300750.csv']:
        fp = os.path.join(KLINE_DIR, fname)
        if os.path.exists(fp):
            df = pd.read_csv(fp)
            df['日期'] = pd.to_datetime(df['日期'])
            print(f"  {fname}: {df['日期'].min().date()} ~ {df['日期'].max().date()} ({len(df)}行)")

if __name__ == '__main__':
    main()
