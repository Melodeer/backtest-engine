#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 2 - 择时分析专员
- 优先：收到Agent1消息后执行择时扫描
- 兜底：每交易日15:30仍未收到消息则自动执行
- 读取自选股列表 → 逐票检测买入/卖出信号 → 加权评分 → 生成报告
- 将买入信号（评分≥2.0）发送给Agent3
"""
import sys, io, os, json, yaml, time, datetime, urllib.request, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, 'team_config.yaml')

# ============================================================
# 1. 评级阈值（从配置读取，兜底用默认值）
# ============================================================
def load_thresholds():
    with open(CFG_PATH, 'r', encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    r = cfg.get('rating', {})
    return {
        'strong_buy': r.get('strong_buy', 3.0),
        'buy': r.get('buy', 2.0),
        'watch_low': r.get('watch', -1.0),
        'sell': r.get('sell', -4.0),
        'strong_sell': r.get('strong_sell', -4.1),
    }

TH = load_thresholds()

# ============================================================
# 2. 信号检测逻辑（精简版，完整版集成自check_signals.py）
# ============================================================
def calc_weighted_score(signals, score_details):
    """
    根据择时系统使用说明计算加权总分
    signals: dict, 包含各信号触发情况
    score_details: dict, 记录加分明细
    返回: (总分, 评级)
    """
    total = 0.0
    details = []

    # --- 买入信号（加权）---
    # 口袋支点: 基础分3 × (强度/9)
    if signals.get('pocket_pivot'):
        strength = signals.get('pp_strength', 0)
        pts = 3.0 * (strength / 9.0)
        total += pts
        details.append(f'口袋支点 {strength}/9 → +{pts:.1f}')

    # N倍股低吸: 基础分3 × (强度/7)
    if signals.get('n_beam_pullback'):
        strength = signals.get('nb_strength', 0)
        pts = 3.0 * (strength / 7.0)
        total += pts
        details.append(f'N倍股低吸 {strength}/7 → +{pts:.1f}')

    # 顺向火车轨回踩: 基础分2 × (强度/8)
    if signals.get('train_track'):
        strength = signals.get('tt_strength', 0)
        pts = 2.0 * (strength / 8.0)
        total += pts
        details.append(f'火车轨回踩 {strength}/8 → +{pts:.1f}')

    # 右侧买点: 基础分2 × (强度/7)
    if signals.get('right_side'):
        strength = signals.get('rs_strength', 0)
        pts = 2.0 * (strength / 7.0)
        total += pts
        details.append(f'右侧买点 {strength}/7 → +{pts:.1f}')

    # --- 卖出信号（固定减分）---
    if signals.get('stop_loss'):
        total -= 5.0
        details.append('止损 → -5.0')
    if signals.get('ma10_death_cross'):
        total -= 4.0
        details.append('MA10死叉MA20 → -4.0')
    if signals.get('stop_warn'):
        total -= 3.0
        details.append('止损预警 → -3.0')
    if signals.get('break_ma20'):
        total -= 3.0
        details.append('跌破MA20 → -3.0')
    if signals.get('volume_stagnation'):
        total -= 2.0
        details.append('放量滞涨 → -2.0')
    if signals.get('连续下跌'):
        total -= 2.0
        details.append('连续下跌≥3天 → -2.0')

    # --- 兜底规则：无信号时看均线 ---
    if not any([signals.get(k) for k in ['pocket_pivot','n_beam_pullback','train_track','right_side',
                                      'stop_loss','ma10_death_cross','stop_warn','break_ma20',
                                      'volume_stagnation','连续下跌']]):
        if signals.get('ma10_above_ma20'):
            total += 1.0
            details.append('均线多头 → +1.0')
        else:
            total -= 1.0
            details.append('均线空头 → -1.0')

    # --- 确定评级 ---
    if total >= TH['strong_buy']:
        rating = '强烈买入'
        rating_emoji = '🟢🟢🟢'
    elif total >= TH['buy']:
        rating = '买入'
        rating_emoji = '🟢🟢'
    elif total >= TH['watch_low']:
        rating = '观望'
        rating_emoji = '🟡'
    elif total >= TH['strong_sell']:
        rating = '卖出'
        rating_emoji = '🔴'
    else:
        rating = '强烈卖出'
        rating_emoji = '🔴🔴🔴'

    return total, rating, rating_emoji, ' | '.join(details)

# ============================================================
# 3. 从westock API获取K线数据
# ============================================================
def fetch_daily_kline(code, start='20250001', end='20270001'):
    """从westock API获取日K数据"""
    url = f'https://api.westock.com.cn/api/v1/quote/daily?code={code}&start={start}&end={end}'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        if data.get('code') == 0 and data.get('data'):
            return data['data']
    except Exception as e:
        pass
    return None

def detect_signals(df, buy_price=None):
    """
    检测单只股票的所有信号
    df: DataFrame with columns [date, 收盘, 成交量, ...]
    buy_price: 买入价（如有持仓）
    返回: signals dict
    """
    signals = {
        'pocket_pivot': False, 'pp_strength': 0,
        'n_beam_pullback': False, 'nb_strength': 0,
        'train_track': False, 'tt_strength': 0,
        'right_side': False, 'rs_strength': 0,
        'stop_loss': False, 'stop_warn': False,
        'ma10_death_cross': False,
        'break_ma20': False,
        'volume_stagnation': False,
        '连续下跌': False,
        'ma10_above_ma20': False,
    }
    if df is None or len(df) < 30:
        return signals

    # 计算均线
    df = df.copy()
    df['ma10'] = df['收盘'].rolling(10).mean()
    df['ma20'] = df['收盘'].rolling(20).mean()
    df['ma50'] = df['收盘'].rolling(50).mean()
    df['ma120'] = df['收盘'].rolling(120).mean()
    df['ma250'] = df['收盘'].rolling(250).mean()
    df['vol_ma20'] = df['成交量'].rolling(20).mean()

    latest = df.iloc[-1]
    prev = df.iloc[-2] if len(df) >= 2 else latest

    # 均线方向
    signals['ma10_above_ma20'] = latest['ma10'] > latest['ma20']

    # --- 口袋支点检测（简化版）---
    if len(df) >= 10:
        today_vol = latest['成交量']
        max_vol_10 = df['成交量'].iloc[-10:].max()
        today_chg = (latest['收盘'] - df['收盘'].iloc[-2]) / df['收盘'].iloc[-2] * 100 if len(df) >= 2 else 0
        high_250 = df['收盘'].iloc[-250:].max() if len(df) >= 250 else df['收盘'].max()

        if (today_vol >= max_vol_10 and
            today_chg >= 3.0 and
            latest['收盘'] < high_250 and
            latest['收盘'] > latest['ma20']):
            signals['pocket_pivot'] = True
            # 简易强度评分（满分9）：RPS/放量/涨幅/基底/均线
            strength = 0
            if today_vol >= max_vol_10 * 1.5:
                strength += 3
            elif today_vol >= max_vol_10:
                strength += 2
            if today_chg >= 7.0:
                strength += 2
            elif today_chg >= 5.0:
                strength += 1
            if latest['收盘'] > latest['ma20']:
                strength += 1
            # 有基底（60日内有≥8%回调）
            lows_60 = df['收盘'].iloc[-60:].min()
            high_60 = df['收盘'].iloc[-60:].max()
            if (high_60 - lows_60) / high_60 >= 0.08:
                strength += 2
            signals['pp_strength'] = min(strength, 9)

    # --- 右侧买点检测（简化版）---
    if signals['ma10_above_ma20']:
        # 近5天有缩量（成交量< ma20_vol * 0.7）
        vol_ma20 = latest['vol_ma20']
        low_vol = any(df['成交量'].iloc[-5:] < vol_ma20 * 0.7)
        # 今日放量
        today_vol = latest['成交量']
        if (low_vol and
            today_vol >= vol_ma20 * 1.2 and
            latest['收盘'] >= df['收盘'].iloc[-10:].max()):
            signals['right_side'] = True
            strength = 0
            if today_vol >= vol_ma20 * 1.5:
                strength += 2
            if (latest['收盘'] - df['收盘'].iloc[-2]) / df['收盘'].iloc[-2] * 100 >= 5.0:
                strength += 1
            if low_vol:
                strength += 2
            signals['rs_strength'] = min(strength, 7)

    # --- 卖出信号检测 ---
    if buy_price is not None:
        loss_pct = (latest['收盘'] - buy_price) / buy_price * 100
        if loss_pct <= -8.0:
            signals['stop_loss'] = True
        elif loss_pct <= -5.0:
            signals['stop_warn'] = True

    if latest['收盘'] < latest['ma20']:
        signals['break_ma20'] = True

    if (prev['ma10'] > prev['ma20'] and
        latest['ma10'] <= latest['ma20']):
        signals['ma10_death_cross'] = True

    # 连续下跌
    if len(df) >= 3:
        down_days = 0
        for i in range(1, min(6, len(df))):
            if df['收盘'].iloc[-i] < df['收盘'].iloc[-i-1]:
                down_days += 1
            else:
                break
        if down_days >= 3:
            signals['连续下跌'] = True

    # 放量滞涨
    if len(df) >= 5:
        avg_vol_5 = df['成交量'].iloc[-5:].mean()
        avg_chg_5 = ((df['收盘'].iloc[-1] - df['收盘'].iloc[-5]) / df['收盘'].iloc[-5]) * 100
        if avg_vol_5 >= latest['vol_ma20'] * 1.5 and abs(avg_chg_5) < 3.0:
            signals['volume_stagnation'] = True

    return signals

# ============================================================
# 4. 主流程：扫描自选股
# ============================================================
def scan_watchlist(watchlist_path, date_str):
    """扫描自选股，生成择时报告"""
    import pandas as pd

    if not os.path.exists(watchlist_path):
        print(f"❌ 自选股文件不存在: {watchlist_path}")
        return None

    df_wl = pd.read_csv(watchlist_path, dtype={'代码': str})
    print(f"已读取自选股: {len(df_wl)} 只")

    results = []
    for idx, row in df_wl.iterrows():
        code = str(row['代码']).zfill(6)
        name = row['名称']

        # 获取K线
        kline = fetch_daily_kline(code)
        if not kline:
            continue

        df_k = pd.DataFrame(kline)
        if 'date' in df_k.columns:
            df_k['date'] = pd.to_datetime(df_k['date'])
            df_k = df_k.sort_values('date')

        signals = detect_signals(df_k)
        score, rating, emoji, detail = calc_weighted_score(signals, {})

        results.append({
            '代码': code,
            '名称': name,
            '评分': round(score, 1),
            '评级': rating,
            'emoji': emoji,
            '评分明细': detail,
            '信号日收盘价': round(df_k['收盘'].iloc[-1], 2) if '收盘' in df_k.columns else None,
        })

        if (idx + 1) % 20 == 0:
            print(f"  进度: {idx+1}/{len(df_wl)}")
        time.sleep(0.1)

    return pd.DataFrame(results)

# ============================================================
# 5. 生成报告和通知Agent3
# ============================================================
def generate_report(df, date_str):
    """生成择时交易指令报告"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment

    wb = Workbook()
    ws = wb.active
    ws.title = "择时交易指令"

    header_fill = PatternFill("solid", fgColor="366092")
    header_font = Font(bold=True, color="FFFFFF")

    ws['A1'] = f"择时交易指令 {date_str}"
    ws['A1'].font = Font(bold=True, size=14)
    ws.merge_cells('A1:H1')

    headers = ['代码', '名称', '评分', '评级', '评分明细', '信号日收盘价', '备注']
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=3, column=col, value=h)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal='center')

    for row_idx, (_, r) in enumerate(df.iterrows(), 4):
        ws.cell(row=row_idx, column=1, value=r['代码'])
        ws.cell(row=row_idx, column=2, value=r['名称'])
        ws.cell(row=row_idx, column=3, value=r['评分'])
        ws.cell(row=row_idx, column=4, value=f"{r['emoji']} {r['评级']}")
        ws.cell(row=row_idx, column=5, value=r['评分明细'])
        ws.cell(row=row_idx, column=6, value=r['信号日收盘价'])

    out_path = os.path.join(BASE, 'output', 'timing', f'择时交易指令_{date_str}.xlsx')
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    wb.save(out_path)
    print(f"✅ 择时报告已生成: {out_path}")
    return out_path, df[df['评分'] >= TH['buy']].to_dict('records')

def notify_agent3(buy_list, date_str):
    """将买入信号发送给Agent3"""
    msg = {
        "from": "agent2",
        "to": "agent3",
        "type": "buy_signals",
        "date": date_str,
        "buy_list": buy_list,
        "timestamp": datetime.datetime.now().isoformat()
    }
    msg_path = os.path.join(BASE, 'output', 'agent_msgs', f'{date_str}_agent2_to_agent3.json')
    os.makedirs(os.path.dirname(msg_path), exist_ok=True)
    with open(msg_path, 'w', encoding='utf-8') as f:
        json.dump(msg, f, ensure_ascii=False, indent=2)
    print(f"✅ 已通知Agent3: {len(buy_list)} 只买入信号")

# ============================================================
# 6. 主入口
# ============================================================
if __name__ == '__main__':
    date_str = datetime.datetime.now().strftime('%Y-%m-%d')
    print(f"{'='*60}")
    print(f"  Agent 2 - 择时分析专员")
    print(f"  执行时间: {date_str}")
    print(f"{'='*60}")

    with open(CFG_PATH, 'r', encoding='utf-8') as f:
        cfg = yaml.safe_load(f)

    watchlist_path = cfg['watchlist']['input']

    # 检查是否有Agent1的消息
    msg_dir = os.path.join(BASE, 'output', 'agent_msgs')
    agent1_msg = None
    if os.path.exists(msg_dir):
        for fn in os.listdir(msg_dir):
            if fn.endswith('_agent1_to_agent2.json'):
                with open(os.path.join(msg_dir, fn), 'r') as f:
                    agent1_msg = json.load(f)
                break

    if agent1_msg:
        print(f"✅ 收到Agent1消息: {agent1_msg.get('date')}")
        watchlist_path = agent1_msg.get('watchlist_path', watchlist_path)

    print(f"开始扫描自选股: {watchlist_path}")
    df_result = scan_watchlist(watchlist_path, date_str)

    if df_result is not None:
        out_path, buy_list = generate_report(df_result, date_str)
        if buy_list:
            notify_agent3(buy_list, date_str)
        print(f"\n{'='*60}")
        print(f"  Agent 2 任务完成")
        print(f"  买入信号: {len(buy_list)} 只")
        print(f"  报告: {out_path}")
        print(f"{'='*60}")
    else:
        print("❌ 扫描失败")
