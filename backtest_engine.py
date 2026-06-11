#!/usr/bin/env python3
"""
择时模型回测引擎 v1.0
回测期：2026-01-05 ~ 2026-05-30
股票池：RPS90自选股（353只）
策略：口袋支点 / N倍股低吸 / 顺向火车轨 / 右侧买点
信号评级：2A（≥2.0买入）/ 3A（≥3.0强烈买入）
"""

import pandas as pd
import numpy as np
import os
import json
from datetime import datetime, timedelta
import warnings
warnings.filterwarnings('ignore')

# ============================================================
# 参数配置
# ============================================================
KLINE_DIR = 'C:/Users/Administrator/WorkBuddy/20260428082847/cache/kline'
STOCK_LIST_FILE = 'C:/Users/Administrator/WorkBuddy/20260428082847/cache/backtest_stocks.json'
OUTPUT_DIR = 'C:/Users/Administrator/WorkBuddy/20260428082847/output/backtest'

START_DATE = '2026-01-05'
END_DATE = '2026-06-11'
INIT_CAPITAL = 1_000_000  # 初始资金 100万

# 信号阈值
SCORE_2A = 2.0   # 买入
SCORE_3A = 3.0   # 强烈买入

# 仓位控制
MAX_POSITIONS = 10         # 最大持仓数
POSITION_RATIO = 0.10      # 每笔仓位比例（10%）
SCORE_3A_RATIO = 0.15      # 3A信号仓位（15%）

# 风控参数
STOP_LOSS = 0.92           # 止损：亏损≥8%
WARN_LINE = 0.95           # 预警：亏损≥5%
TP_WATCH_GAIN = 1.20       # 止盈观察：盈利≥20%
TP_FOLLOW_GAIN = 1.30      # 跟随止盈：盈利≥30%
TP_STEP = 0.05             # 每涨5%卖50%

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ============================================================
# 技术指标计算
# ============================================================
def calc_indicators(df):
    """计算MA、MACD、KDJ、成交量等技术指标"""
    df = df.sort_values('日期').reset_index(drop=True)
    close = df['收盘']
    high = df['最高']
    low = df['最低']
    vol = df['成交量']
    
    # MA系列
    df['ma5'] = close.rolling(5).mean()
    df['ma10'] = close.rolling(10).mean()
    df['ma20'] = close.rolling(20).mean()
    df['ma30'] = close.rolling(30).mean()
    df['ma60'] = close.rolling(60).mean()
    
    # 成交量均线
    df['vol_ma5'] = vol.rolling(5).mean()
    df['vol_ma10'] = vol.rolling(10).mean()
    df['vol_ma20'] = vol.rolling(20).mean()
    
    # MACD (EMA12 - EMA26)
    ema12 = close.ewm(span=12).mean()
    ema26 = close.ewm(span=26).mean()
    df['dif'] = ema12 - ema26
    df['dea'] = df['dif'].ewm(span=9).mean()
    df['macd'] = 2 * (df['dif'] - df['dea'])
    
    # RSI
    delta = close.diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    df['rsi'] = 100 - (100 / (1 + rs))
    
    # 振幅（当日涨跌幅绝对值）
    df['change_pct'] = close.pct_change() * 100
    
    # 成交量比（相对20日均量）
    df['vol_ratio'] = vol / df['vol_ma20']
    
    # 涨停标记（涨幅>9.5%）
    df['limit_up'] = df['change_pct'] > 9.5
    # 是否突破新高（20日）
    df['high20'] = high.rolling(20).max()
    df['break_high20'] = high > df['high20'].shift(1)
    
    return df


# ============================================================
# 择时评分函数
# ============================================================
def calc_timing_score(df, idx):
    """
    对df[idx]这一天计算择时评分
    返回 (score, signal_type, signal_detail)
    """
    if idx < 30:
        return 0, 'none', ''
    
    row = df.iloc[idx]
    prev = df.iloc[idx-1]
    
    close = row['收盘']
    open_p = row['开盘']
    high = row['最高']
    low = row['最低']
    vol = row['成交量']
    
    ma5 = row['ma5']
    ma10 = row['ma10']
    ma20 = row['ma20']
    ma30 = row['ma30']
    ma60 = row['ma60']
    vol_ma20 = row['vol_ma20']
    dif = row['dif']
    dea = row['dea']
    macd = row['macd']
    rsi = row['rsi']
    change_pct = row['change_pct']
    
    if pd.isna(ma20) or pd.isna(vol_ma20) or vol_ma20 == 0:
        return 0, 'none', ''
    
    vol_ratio = vol / vol_ma20 if vol_ma20 > 0 else 0
    
    score = 0
    signals = []
    
    # ----------------------------------------------------------------
    # 1. 口袋支点 (Pocket Pivot)
    #    条件：收盘>MA10，今日成交量 > 过去10日任一下跌日的成交量
    #    评分：3 × (强度/9)，最高3分
    # ----------------------------------------------------------------
    pocket_score = 0
    if close > ma10 and pd.notna(ma10):
        # 最近10天的下跌日成交量
        down_vols = []
        for j in range(max(0, idx-10), idx):
            if df.iloc[j]['change_pct'] < 0:
                down_vols.append(df.iloc[j]['成交量'])
        
        pocket_strength = 0
        # 条件检查
        if close > ma10: pocket_strength += 2
        if close > ma20: pocket_strength += 1
        if close > ma30: pocket_strength += 1
        if close > ma60: pocket_strength += 1
        if vol_ratio > 1.5: pocket_strength += 1
        if vol_ratio > 2.0: pocket_strength += 1
        if down_vols and vol > max(down_vols): pocket_strength += 1
        if change_pct > 2: pocket_strength += 1
        
        if pocket_strength >= 4:
            ps = min(pocket_strength, 9)
            pocket_score = 3 * (ps / 9)
            score += pocket_score
            signals.append(f"口袋支点{ps}/9")
    
    # ----------------------------------------------------------------
    # 2. N倍股低吸 (Low Base)
    #    条件：MA10上穿MA20（金叉），回调到MA10附近，量缩
    #    评分：3 × (强度/7)，最高3分
    # ----------------------------------------------------------------
    low_base_score = 0
    if pd.notna(ma10) and pd.notna(ma20) and pd.notna(prev['ma10']) and pd.notna(prev['ma20']):
        # MA10在MA20上方（多头）
        if ma10 > ma20:
            low_base_strength = 0
            # 价格在MA10~MA20之间（低吸区间）
            if ma20 <= close <= ma10 * 1.03:
                low_base_strength += 2
            # 量缩（今日量 < 5日均量）
            if pd.notna(row['vol_ma5']) and vol < row['vol_ma5']:
                low_base_strength += 1
            # MACD金叉或DIF>0
            if pd.notna(dif) and dif > 0:
                low_base_strength += 1
            # MA10斜率向上
            if idx >= 2 and pd.notna(df.iloc[idx-2]['ma10']):
                if ma10 > df.iloc[idx-2]['ma10']:
                    low_base_strength += 1
            # 昨日金叉（MA10刚上穿MA20）
            if prev['ma10'] <= prev['ma20'] and ma10 > ma20:
                low_base_strength += 2
            
            if low_base_strength >= 3:
                ls = min(low_base_strength, 7)
                low_base_score = 3 * (ls / 7)
                score += low_base_score
                signals.append(f"N倍股低吸{ls}/7")
    
    # ----------------------------------------------------------------
    # 3. 顺向火车轨 (Trend Follow)
    #    条件：MA多头排列，价格突破近20日高点
    #    评分：2 × (强度/8)，最高2分
    # ----------------------------------------------------------------
    trend_score = 0
    if pd.notna(ma5) and pd.notna(ma10) and pd.notna(ma20) and pd.notna(ma30):
        trend_strength = 0
        # MA多头排列
        if ma5 > ma10: trend_strength += 2
        if ma10 > ma20: trend_strength += 1
        if ma20 > ma30: trend_strength += 1
        # 价格在所有均线上方
        if close > ma5: trend_strength += 1
        # 突破近高
        if row['break_high20']: trend_strength += 2
        # MACD>0
        if pd.notna(macd) and macd > 0: trend_strength += 1
        
        if trend_strength >= 4:
            ts = min(trend_strength, 8)
            trend_score = 2 * (ts / 8)
            score += trend_score
            signals.append(f"顺向火车轨{ts}/8")
    
    # ----------------------------------------------------------------
    # 4. 右侧买点 (Right Side Entry)
    #    条件：调整后放量反弹，收盘突破短期阻力
    #    评分：2 × (强度/7)，最高2分
    # ----------------------------------------------------------------
    right_side_score = 0
    # 计算近5日的涨跌情况
    if idx >= 5:
        recent_changes = [df.iloc[idx-j]['change_pct'] for j in range(1, 6)]
        down_days = sum(1 for c in recent_changes if c < 0)
        # 近期有调整（≥2天下跌），今日反弹
        if down_days >= 2 and change_pct > 0:
            rs_strength = 0
            if change_pct > 1: rs_strength += 1
            if change_pct > 3: rs_strength += 1
            if vol_ratio > 1.5: rs_strength += 2
            if close > ma10 and pd.notna(ma10): rs_strength += 1
            if close > prev['收盘']: rs_strength += 1
            # 收盘价 > 开盘价（阳线）
            if close > open_p: rs_strength += 1
            
            if rs_strength >= 3:
                rs = min(rs_strength, 7)
                right_side_score = 2 * (rs / 7)
                score += right_side_score
                signals.append(f"右侧买点{rs}/7")
    
    # ----------------------------------------------------------------
    # 均线加减分
    # ----------------------------------------------------------------
    if score == 0:
        if pd.notna(ma10) and pd.notna(ma20):
            if ma5 > ma10 > ma20:
                score += 1
                signals.append("均线多头")
            elif ma5 < ma10 < ma20:
                score -= 1
                signals.append("均线空头")
    
    # ----------------------------------------------------------------
    # 负向信号（下跌趋势扣分）
    # ----------------------------------------------------------------
    # 均线死叉
    if pd.notna(ma10) and pd.notna(ma20) and pd.notna(prev['ma10']) and pd.notna(prev['ma20']):
        if prev['ma10'] >= prev['ma20'] and ma10 < ma20:
            score -= 2
            signals.append("MA10死叉MA20")
    
    # 放量大跌
    if change_pct < -5 and vol_ratio > 2:
        score -= 3
        signals.append(f"放量大跌{change_pct:.1f}%")
    
    signal_detail = ' + '.join(signals) if signals else '无信号'
    
    # 确定信号类型
    if score >= SCORE_3A:
        signal_type = '3A'
    elif score >= SCORE_2A:
        signal_type = '2A'
    elif score > 0:
        signal_type = 'watch'
    elif score < 0:
        signal_type = 'sell'
    else:
        signal_type = 'none'
    
    return round(score, 2), signal_type, signal_detail


# ============================================================
# 回测引擎
# ============================================================
def run_backtest():
    print("=" * 60)
    print("择时模型回测引擎 v1.0")
    print(f"回测期：{START_DATE} ~ {END_DATE}")
    print(f"初始资金：{INIT_CAPITAL:,}")
    print("=" * 60)
    
    # 加载股票列表
    with open(STOCK_LIST_FILE, 'r', encoding='utf-8') as f:
        stocks = json.load(f)
    
    # 加载K线数据并计算指标
    print("\n[1/4] 加载K线数据并计算指标...")
    stock_data = {}
    for s in stocks:
        code = s['code']
        fname = f"{KLINE_DIR}/{code}.csv"
        if not os.path.exists(fname):
            continue
        try:
            df = pd.read_csv(fname, encoding='utf-8')
            df['日期'] = pd.to_datetime(df['日期'])
            df = df[(df['日期'] >= START_DATE) & (df['日期'] <= END_DATE)]
            if len(df) < 20:
                continue
            df = calc_indicators(df)
            stock_data[code] = {'df': df, 'name': s['name'], 'industry': s.get('industry', '')}
        except:
            pass
    print(f"   成功加载 {len(stock_data)} 只股票")
    
    # 获取所有交易日
    all_dates = set()
    for v in stock_data.values():
        for d in v['df']['日期'].tolist():
            all_dates.add(d)
    all_dates = sorted(all_dates)
    print(f"   共 {len(all_dates)} 个交易日")
    
    # ============================================================
    # 回测主循环
    # ============================================================
    print("\n[2/4] 执行回测...")
    
    capital = INIT_CAPITAL
    positions = {}       # {code: {shares, cost, entry_date, entry_price, max_price, signal_type}}
    trade_log = []       # 所有交易记录
    daily_equity = []    # 每日权益
    signal_stats = []    # 每日信号统计
    
    for date_idx, trade_date in enumerate(all_dates):
        date_str = trade_date.strftime('%Y-%m-%d')
        
        # --- 当日先检查持仓（止损/止盈）---
        codes_to_sell = []
        for code, pos in positions.items():
            if code not in stock_data:
                continue
            df = stock_data[code]['df']
            today_rows = df[df['日期'] == trade_date]
            if today_rows.empty:
                continue
            row = today_rows.iloc[0]
            cur_price = row['收盘']
            
            # 更新最高价
            if cur_price > pos['max_price']:
                pos['max_price'] = cur_price
            
            ratio = cur_price / pos['entry_price']
            sell_reason = None
            sell_ratio = 1.0  # 默认全仓卖出
            
            # 止损
            if ratio <= STOP_LOSS:
                sell_reason = f'止损({ratio:.1%})'
                sell_ratio = 1.0
            # 均线死叉卖出
            elif pd.notna(row['ma10']) and pd.notna(row['ma20']):
                df_prev = df[df['日期'] < trade_date]
                if len(df_prev) > 0:
                    prev_row = df_prev.iloc[-1]
                    if pd.notna(prev_row['ma10']) and pd.notna(prev_row['ma20']):
                        if prev_row['ma10'] >= prev_row['ma20'] and row['ma10'] < row['ma20']:
                            sell_reason = 'MA10死叉MA20'
                            sell_ratio = 1.0
            
            # 跟随止盈
            if sell_reason is None:
                max_ratio = pos['max_price'] / pos['entry_price']
                if max_ratio >= TP_FOLLOW_GAIN:
                    # 每涨5%台阶卖50%
                    steps = int((max_ratio - TP_FOLLOW_GAIN) / TP_STEP)
                    sold_steps = pos.get('sold_steps', 0)
                    if steps > sold_steps:
                        sell_reason = f'跟随止盈(最高{max_ratio:.1%})'
                        sell_ratio = 0.5
                        pos['sold_steps'] = steps
                        sell_ratio = 0.5  # 卖50%
                        # 部分卖出处理
                        sell_shares = int(pos['shares'] * sell_ratio)
                        if sell_shares > 0:
                            proceeds = sell_shares * cur_price * 0.999  # 扣手续费
                            pos['shares'] -= sell_shares
                            capital += proceeds
                            trade_log.append({
                                'date': date_str,
                                'code': code,
                                'name': stock_data[code]['name'],
                                'action': 'SELL_PARTIAL',
                                'price': cur_price,
                                'shares': sell_shares,
                                'value': proceeds,
                                'reason': sell_reason,
                                'signal_type': pos['signal_type'],
                                'entry_price': pos['entry_price'],
                                'return_pct': (cur_price / pos['entry_price'] - 1) * 100
                            })
                        sell_reason = None  # 不再走全仓卖出
            
            if sell_reason:
                codes_to_sell.append((code, cur_price, sell_reason))
        
        # 执行卖出
        for code, price, reason in codes_to_sell:
            if code not in positions:
                continue
            pos = positions[code]
            shares = pos['shares']
            proceeds = shares * price * 0.999
            capital += proceeds
            ret_pct = (price / pos['entry_price'] - 1) * 100
            trade_log.append({
                'date': date_str,
                'code': code,
                'name': stock_data[code]['name'],
                'action': 'SELL',
                'price': price,
                'shares': shares,
                'value': proceeds,
                'reason': reason,
                'signal_type': pos['signal_type'],
                'entry_price': pos['entry_price'],
                'return_pct': ret_pct,
                'hold_days': (trade_date - pos['entry_date']).days
            })
            del positions[code]
        
        # --- 当日扫描信号（用收盘价，次日开盘买入）---
        day_signals_2a = []
        day_signals_3a = []
        
        for code, sv in stock_data.items():
            df = sv['df']
            today_rows = df[df['日期'] == trade_date]
            if today_rows.empty:
                continue
            idx = today_rows.index[0] - df.index[0]
            # 确保有足够历史
            if idx < 30:
                continue
            score, sig_type, sig_detail = calc_timing_score(df, idx)
            if sig_type == '3A':
                day_signals_3a.append((code, sv['name'], score, sig_detail, df.iloc[idx]))
            elif sig_type == '2A':
                day_signals_2a.append((code, sv['name'], score, sig_detail, df.iloc[idx]))
        
        # 记录信号统计
        signal_stats.append({
            'date': date_str,
            'signals_3a': len(day_signals_3a),
            'signals_2a': len(day_signals_2a),
            'total_signals': len(day_signals_3a) + len(day_signals_2a),
            'positions': len(positions)
        })
        
        # --- 次日买入（模拟次日开盘）---
        if date_idx + 1 < len(all_dates):
            next_date = all_dates[date_idx + 1]
            
            # 合并信号，3A优先
            all_signals = [(c, n, s, d, 'signal_3A') for c, n, s, d, _ in sorted(day_signals_3a, key=lambda x: -x[2])]
            all_signals += [(c, n, s, d, 'signal_2A') for c, n, s, d, _ in sorted(day_signals_2a, key=lambda x: -x[2])]
            
            for code, name, score, detail, cur_row in all_signals:
                # 已持仓跳过
                if code in positions:
                    continue
                # 持仓数量限制
                if len(positions) >= MAX_POSITIONS:
                    break
                
                # 获取次日数据
                next_rows = stock_data[code]['df'][stock_data[code]['df']['日期'] == next_date]
                if next_rows.empty:
                    continue
                next_row = next_rows.iloc[0]
                entry_price = next_row['开盘']
                
                # 涨停无法买入
                if next_row['change_pct'] > 9.5 and next_row['开盘'] >= next_row['收盘'] * 0.99:
                    continue
                
                # 计算仓位
                sig_type = '3A' if score >= SCORE_3A else '2A'
                ratio = SCORE_3A_RATIO if sig_type == '3A' else POSITION_RATIO
                invest = capital * ratio
                if invest > capital * 0.9:
                    continue
                shares = int(invest / entry_price / 100) * 100
                if shares <= 0:
                    continue
                cost = shares * entry_price * 1.001  # 手续费
                if cost > capital:
                    continue
                
                capital -= cost
                positions[code] = {
                    'shares': shares,
                    'cost': cost,
                    'entry_price': entry_price,
                    'entry_date': next_date,
                    'max_price': entry_price,
                    'signal_type': sig_type,
                    'score': score,
                    'signal_detail': detail,
                    'sold_steps': 0
                }
                trade_log.append({
                    'date': next_date.strftime('%Y-%m-%d'),
                    'code': code,
                    'name': name,
                    'action': 'BUY',
                    'price': entry_price,
                    'shares': shares,
                    'value': cost,
                    'reason': f'信号:{detail}',
                    'signal_type': sig_type,
                    'score': score,
                    'entry_price': entry_price,
                    'return_pct': 0
                })
        
        # 计算当日权益
        pos_value = 0
        for code, pos in positions.items():
            if code not in stock_data:
                continue
            df = stock_data[code]['df']
            today_rows = df[df['日期'] == trade_date]
            if not today_rows.empty:
                pos_value += pos['shares'] * today_rows.iloc[0]['收盘']
        
        total_equity = capital + pos_value
        daily_equity.append({
            'date': date_str,
            'cash': capital,
            'pos_value': pos_value,
            'total': total_equity,
            'return_pct': (total_equity / INIT_CAPITAL - 1) * 100,
            'n_positions': len(positions)
        })
    
    # ============================================================
    # 强制平仓（回测结束）
    # ============================================================
    last_date = all_dates[-1]
    last_date_str = last_date.strftime('%Y-%m-%d')
    for code, pos in list(positions.items()):
        if code not in stock_data:
            continue
        df = stock_data[code]['df']
        last_rows = df[df['日期'] == last_date]
        if last_rows.empty:
            last_rows = df.tail(1)
        if last_rows.empty:
            continue
        price = last_rows.iloc[0]['收盘']
        shares = pos['shares']
        proceeds = shares * price * 0.999
        capital += proceeds
        ret_pct = (price / pos['entry_price'] - 1) * 100
        trade_log.append({
            'date': last_date_str,
            'code': code,
            'name': stock_data[code]['name'],
            'action': 'SELL_FINAL',
            'price': price,
            'shares': shares,
            'value': proceeds,
            'reason': '回测结束平仓',
            'signal_type': pos['signal_type'],
            'entry_price': pos['entry_price'],
            'return_pct': ret_pct,
            'hold_days': (last_date - pos['entry_date']).days
        })
    
    final_equity = capital
    print(f"\n[3/4] 回测完成!")
    print(f"   最终权益: {final_equity:,.0f}")
    print(f"   总收益率: {(final_equity/INIT_CAPITAL-1)*100:.2f}%")
    print(f"   交易次数: {len(trade_log)}")
    
    # ============================================================
    # 统计分析
    # ============================================================
    print("\n[4/4] 生成统计报告...")
    
    df_equity = pd.DataFrame(daily_equity)
    df_trades = pd.DataFrame(trade_log)
    df_signals = pd.DataFrame(signal_stats)
    
    # 卖出交易
    sells = df_trades[df_trades['action'].isin(['SELL', 'SELL_FINAL'])]
    
    stats = {}
    if len(sells) > 0:
        win_trades = sells[sells['return_pct'] > 0]
        lose_trades = sells[sells['return_pct'] <= 0]
        stats['total_trades'] = len(sells)
        stats['win_trades'] = len(win_trades)
        stats['lose_trades'] = len(lose_trades)
        stats['win_rate'] = len(win_trades) / len(sells) * 100
        stats['avg_return'] = sells['return_pct'].mean()
        stats['avg_win'] = win_trades['return_pct'].mean() if len(win_trades) > 0 else 0
        stats['avg_loss'] = lose_trades['return_pct'].mean() if len(lose_trades) > 0 else 0
        stats['max_return'] = sells['return_pct'].max()
        stats['min_return'] = sells['return_pct'].min()
        stats['avg_hold_days'] = sells.get('hold_days', pd.Series([0])).mean() if 'hold_days' in sells.columns else 0
        
        # 按信号级别统计
        for sig in ['3A', '2A']:
            sig_sells = sells[sells['signal_type'] == sig]
            if len(sig_sells) > 0:
                stats[f'{sig}_trades'] = len(sig_sells)
                stats[f'{sig}_win_rate'] = len(sig_sells[sig_sells['return_pct'] > 0]) / len(sig_sells) * 100
                stats[f'{sig}_avg_return'] = sig_sells['return_pct'].mean()
    
    # 最大回撤
    if len(df_equity) > 0:
        equity_series = df_equity['total'].values
        max_dd = 0
        peak = equity_series[0]
        for v in equity_series:
            if v > peak:
                peak = v
            dd = (peak - v) / peak
            if dd > max_dd:
                max_dd = dd
        stats['max_drawdown'] = max_dd * 100
        stats['final_return'] = (final_equity / INIT_CAPITAL - 1) * 100
        stats['final_equity'] = final_equity
        stats['init_capital'] = INIT_CAPITAL
    
    # 信号统计
    if len(df_signals) > 0:
        stats['total_3a_signals'] = df_signals['signals_3a'].sum()
        stats['total_2a_signals'] = df_signals['signals_2a'].sum()
        stats['avg_daily_3a'] = df_signals['signals_3a'].mean()
        stats['avg_daily_2a'] = df_signals['signals_2a'].mean()
    
    # 保存结果
    df_equity.to_csv(f"{OUTPUT_DIR}/equity_curve.csv", index=False, encoding='utf-8')
    df_trades.to_csv(f"{OUTPUT_DIR}/trade_log.csv", index=False, encoding='utf-8')
    df_signals.to_csv(f"{OUTPUT_DIR}/signal_stats.csv", index=False, encoding='utf-8')
    # 转换numpy类型为Python原生类型
    def convert(v):
        if hasattr(v, 'item'):
            return v.item()
        return v
    stats = {k: convert(v) for k, v in stats.items()}
    with open(f"{OUTPUT_DIR}/backtest_stats.json", 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    
    print(f"\n{'='*60}")
    print(f"回测统计摘要")
    print(f"{'='*60}")
    print(f"初始资金: {INIT_CAPITAL:>15,.0f}")
    print(f"最终权益: {final_equity:>15,.0f}")
    print(f"总收益率: {stats.get('final_return',0):>14.2f}%")
    print(f"最大回撤: {stats.get('max_drawdown',0):>14.2f}%")
    print(f"{'─'*40}")
    print(f"总交易次数: {stats.get('total_trades',0):>13}")
    print(f"胜率:       {stats.get('win_rate',0):>13.1f}%")
    print(f"平均收益:   {stats.get('avg_return',0):>13.2f}%")
    print(f"平均盈利:   {stats.get('avg_win',0):>13.2f}%")
    print(f"平均亏损:   {stats.get('avg_loss',0):>13.2f}%")
    print(f"最大单笔盈利:{stats.get('max_return',0):>12.2f}%")
    print(f"最大单笔亏损:{stats.get('min_return',0):>12.2f}%")
    print(f"{'─'*40}")
    print(f"3A信号交易: {stats.get('3A_trades',0):>13}")
    print(f"3A信号胜率: {stats.get('3A_win_rate',0):>13.1f}%")
    print(f"3A平均收益: {stats.get('3A_avg_return',0):>13.2f}%")
    print(f"2A信号交易: {stats.get('2A_trades',0):>13}")
    print(f"2A信号胜率: {stats.get('2A_win_rate',0):>13.1f}%")
    print(f"2A平均收益: {stats.get('2A_avg_return',0):>13.2f}%")
    print(f"{'─'*40}")
    print(f"累计3A信号: {stats.get('total_3a_signals',0):>13}")
    print(f"累计2A信号: {stats.get('total_2a_signals',0):>13}")
    
    return df_equity, df_trades, df_signals, stats, stock_data


if __name__ == '__main__':
    df_equity, df_trades, df_signals, stats, stock_data = run_backtest()
    print("\n数据已保存到:", OUTPUT_DIR)
