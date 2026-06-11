#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 3 - 持仓跟踪专员 (v2)
- 维护持仓状态文件 positions.json
- 每交易日15:30检查持仓股票最新价和卖出信号
- 生成持仓报告（持有/止盈/止损/继续观察）
- 新建仓：信号次日以开盘价入场（buy_date = T+1）
- 跟随止盈：盈利≥30%启动，每再涨5%卖50%仓位
- 卖出信号：含MACD顶背离、KDJ顶背离
- 数据源：westock → sina → eastmoney 三层fallback
"""
import sys, io, os, json, yaml, time, datetime, urllib.request, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, 'team_config.yaml')
POS_FILE = os.path.join(BASE, 'output', 'positions', 'positions.json')
MSG_DIR = os.path.join(BASE, 'output', 'agent_msgs')

# ============================================================
# 配置加载
# ============================================================
def load_config():
    with open(CFG_PATH, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)

def load_positions():
    if os.path.exists(POS_FILE):
        with open(POS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {'positions': [], 'history': []}

def save_positions(data):
    os.makedirs(os.path.dirname(POS_FILE), exist_ok=True)
    with open(POS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ============================================================
# 数据源：三层 fallback（westock → sina → eastmoney）
# ============================================================
def _westock_fetch(code, start='20260101', end=None):
    """主数据源：westock 日K线"""
    if end is None:
        end = datetime.datetime.now().strftime('%Y%m%d')
    url = f'https://api.westock.com.cn/api/v1/quote/daily?code={code}&start={start}&end={end}'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        if data.get('code') == 0 and data.get('data'):
            return data['data']
    except Exception as e:
        print(f"    [westock] {code} 失败: {e}")
    return None

def _sina_realtime(codes):
    """新浪实时行情（批量）"""
    # codes: list of 'sh600000' 或 'sz000001'
    sina_codes = []
    for c in codes:
        c6 = str(c).zfill(6)
        prefix = 'sh' if c6.startswith(('6', '5')) else 'sz'
        sina_codes.append(f'{prefix}{c6}')
    batch = ','.join(sina_codes)
    url = f'http://hq.sinajs.cn/list={batch}'
    try:
        req = urllib.request.Request(url, headers={
            'Referer': 'http://finance.sina.com.cn',
            'User-Agent': 'Mozilla/5.0'
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            text = resp.read().decode('gbk')
        results = {}
        for line in text.strip().split('\n'):
            if not line.strip() or '="' not in line:
                continue
            eq_pos = line.index('="')
            code_part = line[:eq_pos].split('_')[-1]  # e.g. sh600000 -> 600000
            raw_code = code_part[2:]  # strip sh/sz prefix
            val_part = line[eq_pos+2:].rstrip('";')
            fields = val_part.split(',')
            if len(fields) >= 32:
                name = fields[0]
                open_price = float(fields[1]) if fields[1] else 0
                prev_close = float(fields[2]) if fields[2] else 0
                current = float(fields[3]) if fields[3] else 0
                high = float(fields[4]) if fields[4] else 0
                low = float(fields[5]) if fields[5] else 0
                volume = float(fields[8]) if fields[8] else 0
                turnover = float(fields[9]) if fields[9] else 0
                date_str = fields[30] if len(fields) > 30 else ''
                results[raw_code] = {
                    'name': name, 'open': open_price, 'prev_close': prev_close,
                    'current': current, 'high': high, 'low': low,
                    'volume': volume, 'turnover': turnover, 'date': date_str
                }
        return results
    except Exception as e:
        print(f"    [sina] 批量获取失败: {e}")
    return {}

def _sina_kline(code, period='daily'):
    """新浪日K线数据（用于技术指标计算）"""
    c6 = str(code).zfill(6)
    prefix = 'sh' if c6.startswith(('6', '5')) else 'sz'
    symbol = f'{prefix}{c6}'
    # 新浪K线接口
    url = f'http://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol={symbol}&scale=240&ma=no&datalen=60'
    try:
        req = urllib.request.Request(url, headers={
            'Referer': 'http://finance.sina.com.cn',
            'User-Agent': 'Mozilla/5.0'
        })
        with urllib.request.urlopen(req, timeout=10) as resp:
            text = resp.read().decode('gbk')
        data = json.loads(text)
        # 返回 [{day, open, high, low, close, volume}, ...]
        return data
    except Exception as e:
        print(f"    [sina-kline] {code} 失败: {e}")
    return None

def _eastmoney_fetch(code, start='20260101', end=None):
    """东方财富数据源（第三层fallback）"""
    if end is None:
        end = datetime.datetime.now().strftime('%Y%m%d')
    c6 = str(code).zfill(6)
    prefix = '0' if c6.startswith(('6', '5')) else '1'
    secid = f'{prefix}.{c6}'
    url = f'http://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}&fields1=f1&fields2=f51,f52,f53,f54,f55,f56&klt=101&fqt=1&beg={start}&end={end}'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        if data.get('data') and data['data'].get('klines'):
            rows = []
            for line in data['data']['klines']:
                parts = line.split(',')
                if len(parts) >= 6:
                    rows.append({
                        'date': parts[0], 'open': float(parts[1]),
                        'close': float(parts[2]), 'high': float(parts[3]),
                        'low': float(parts[4]), 'volume': float(parts[5])
                    })
            return rows
    except Exception as e:
        print(f"    [eastmoney] {code} 失败: {e}")
    return None


def fetch_klines(code, days=60):
    """获取K线数据（三层fallback）"""
    start = (datetime.datetime.now() - datetime.timedelta(days=days*2)).strftime('%Y%m%d')
    end = datetime.datetime.now().strftime('%Y%m%d')

    # 第一层：westock
    data = _westock_fetch(code, start, end)
    if data and len(data) >= 20:
        return data, 'westock'

    # 第二层：sina kline
    data = _sina_kline(code)
    if data and len(data) >= 20:
        return data, 'sina'

    # 第三层：eastmoney
    data = _eastmoney_fetch(code, start, end)
    if data and len(data) >= 20:
        return data, 'eastmoney'

    return None, None


def fetch_realtime_prices(codes):
    """批量获取实时价格（优先sina，因为是实时的）"""
    return _sina_realtime(codes)


# ============================================================
# 技术指标计算
# ============================================================
def calc_ma(closes, period):
    """计算均线"""
    if len(closes) < period:
        return None
    return sum(closes[-period:]) / period

def calc_ema(closes, period):
    """计算EMA"""
    if len(closes) < period:
        return None
    k = 2 / (period + 1)
    ema = sum(closes[:period]) / period
    for price in closes[period:]:
        ema = price * k + ema * (1 - k)
    return ema

def calc_macd(closes, fast=12, slow=26, signal=9):
    """计算MACD，返回(dif, dea, macd_hist)"""
    if len(closes) < slow + signal:
        return None, None, None
    difs = []
    # 计算每日DIF
    for i in range(slow - 1, len(closes)):
        fast_ema = calc_ema(list(closes[:i+1]), fast)
        slow_ema = calc_ema(list(closes[:i+1]), slow)
        if fast_ema and slow_ema:
            difs.append(fast_ema - slow_ema)
    if len(difs) < signal:
        return None, None, None
    dea = calc_ema(difs, signal)
    dif = difs[-1]
    macd_hist = (dif - dea) * 2
    return dif, dea, macd_hist

def calc_kdj(highs, lows, closes, n=9, m1=3, m2=3):
    """计算KDJ，返回(K, D, J)"""
    if len(closes) < n:
        return None, None, None
    lowest_low = min(lows[-n:])
    highest_high = max(highs[-n:])
    if highest_high == lowest_low:
        rsv = 50
    else:
        rsv = (closes[-1] - lowest_low) / (highest_high - lowest_low) * 100
    # 简化：用前n日数据计算
    K = rsv  # 近似
    D = K
    J = 3 * K - 2 * D
    # 更精确的迭代计算
    k_val = 50
    d_val = 50
    for i in range(n - 1, len(closes)):
        seg_low = min(lows[max(0, i-n+1):i+1])
        seg_high = max(highs[max(0, i-n+1):i+1])
        if seg_high == seg_low:
            r = 50
        else:
            r = (closes[i] - seg_low) / (seg_high - seg_low) * 100
        k_val = (2/3) * k_val + (1/3) * r  # m1=3
        d_val = (2/3) * d_val + (1/3) * k_val  # m2=3
    j_val = 3 * k_val - 2 * d_val
    return k_val, d_val, j_val


# ============================================================
# 顶背离检测
# ============================================================
def check_macd_top_divergence(closes, lookback=30):
    """
    MACD顶背离检测：
    价格创新高（近lookback日内），但MACD DIF未创新高
    返回 (bool, description)
    """
    if len(closes) < lookback:
        return False, ''

    recent_closes = closes[-lookback:]

    # 找最近的高点
    current_high = max(recent_closes[-5:])  # 近5日最高
    # 找前一个高点（5日之前的高点）
    if len(recent_closes) <= 10:
        return False, ''

    prev_high_idx = -1
    prev_high = 0
    for i in range(len(recent_closes) - 5):
        if recent_closes[i] > prev_high:
            prev_high = recent_closes[i]
            prev_high_idx = i

    if prev_high_idx < 0 or prev_high == 0:
        return False, ''

    # 价格创新高但MACD未创新高
    if current_high > prev_high:
        # 计算前高点和当前高点的MACD
        prev_dif, _, _ = calc_macd(closes[:len(closes) - len(recent_closes) + prev_high_idx + 1])
        curr_dif, _, _ = calc_macd(closes)

        if prev_dif is not None and curr_dif is not None:
            if curr_dif < prev_dif:
                return True, f'MACD顶背离（价格{current_high:.2f}创新高，DIF从{prev_dif:.3f}降至{curr_dif:.3f}）'

    return False, ''

def check_kdj_top_divergence(highs, lows, closes, lookback=30):
    """
    KDJ顶背离检测：
    价格创新高（近lookback日内），但KDJ的K值未创新高
    返回 (bool, description)
    """
    if len(closes) < lookback:
        return False, ''

    recent_closes = closes[-lookback:]

    # 找最近的高点
    current_high = max(recent_closes[-5:])
    if len(recent_closes) <= 10:
        return False, ''

    prev_high_idx = -1
    prev_high = 0
    for i in range(len(recent_closes) - 5):
        if recent_closes[i] > prev_high:
            prev_high = recent_closes[i]
            prev_high_idx = i

    if prev_high_idx < 0 or prev_high == 0:
        return False, ''

    if current_high > prev_high:
        # 计算前高点和当前高点的KDJ
        base_idx = len(closes) - len(recent_closes)
        prev_k, _, _ = calc_kdj(
            highs[:base_idx + prev_high_idx + 1],
            lows[:base_idx + prev_high_idx + 1],
            closes[:base_idx + prev_high_idx + 1]
        )
        curr_k, _, _ = calc_kdj(highs, lows, closes)

        if prev_k is not None and curr_k is not None:
            if curr_k < prev_k:
                return True, f'KDJ顶背离（价格{current_high:.2f}创新高，K值从{prev_k:.1f}降至{curr_k:.1f}）'

    return False, ''


# ============================================================
# 卖出信号检测（v2：含顶背离）
# ============================================================
def check_sell_signal(closes, highs, lows, buy_price, cfg, rating_at_buy=0):
    """
    检测持仓股的卖出信号
    返回 (action: str, reason: str)
      action: 'SELL' | 'WARN' | 'TAKE_PROFIT_WATCH' | 'FOLLOW_TP' | 'HOLD'
    """
    if closes is None or len(closes) < 20:
        return 'HOLD', '数据不足'

    close = closes[-1]
    stop_loss_line = buy_price * cfg['stop_loss']['stop_pct']
    warn_line = buy_price * cfg['stop_loss']['warn_pct']
    tp_cfg = cfg.get('take_profit', {})
    pnl = (close - buy_price) / buy_price

    reasons = []

    # === 1. 止损（强制卖出） ===
    if close <= stop_loss_line:
        return 'SELL', f'止损触发（{close:.2f} ≤ {stop_loss_line:.2f}）'

    # === 2. 预警 ===
    if close <= warn_line:
        reasons.append(f'止损预警（{close:.2f} ≤ {warn_line:.2f}）')

    # === 3. 价格类卖出信号 ===
    # 跌破MA20
    ma20 = calc_ma(list(closes), 20)
    if ma20 and close < ma20:
        reasons.append(f'跌破MA20（{close:.2f} < {ma20:.2f}）')

    # MA10死叉MA20
    if len(closes) >= 21:
        ma10_now = calc_ma(list(closes[-11:]), 10)
        ma20_now = calc_ma(list(closes[-21:]), 20)
        ma10_prev = calc_ma(list(closes[-12:-2]), 10)
        ma20_prev = calc_ma(list(closes[-22:-2]), 20)
        if ma10_prev and ma20_prev and ma10_now and ma20_now:
            if ma10_prev > ma20_prev and ma10_now <= ma20_now:
                reasons.append('MA10死叉MA20')

    # 连续下跌≥3天
    down_days = 0
    for i in range(1, min(6, len(closes))):
        if closes[-i] < closes[-i-1]:
            down_days += 1
        else:
            break
    if down_days >= 3:
        reasons.append(f'连续下跌{down_days}天')

    # === 4. 顶背离信号（v2新增） ===
    macd_div, macd_desc = check_macd_top_divergence(list(closes))
    if macd_div:
        reasons.append(macd_desc)

    kdj_div, kdj_desc = check_kdj_top_divergence(list(highs), list(lows), list(closes))
    if kdj_div:
        reasons.append(kdj_desc)

    # === 5. 止盈判断 ===
    if pnl >= tp_cfg.get('follow_tp_start', 0.30):
        # 跟随止盈：盈利≥30%启动
        step = tp_cfg.get('follow_tp_step', 0.05)
        sell_ratio = tp_cfg.get('follow_tp_sell_ratio', 0.50)
        # 计算应该减仓到第几步
        steps_above = int((pnl - tp_cfg['follow_tp_start']) / step)
        if reasons:
            return 'FOLLOW_TP', f'跟随止盈（盈利{pnl*100:.1f}%，第{steps_above+1}次减仓{sell_ratio*100:.0f}%，有预警信号：{" | ".join(reasons)}）'
        return 'FOLLOW_TP', f'跟随止盈（盈利{pnl*100:.1f}%，第{steps_above+1}次减仓{sell_ratio*100:.0f}%）'

    if pnl >= tp_cfg.get('tp_pct', 0.20):
        # 止盈观察
        if reasons:
            return 'TAKE_PROFIT_WATCH', f'止盈观察（盈利{pnl*100:.1f}%，有预警信号：{" | ".join(reasons)}）'
        return 'TAKE_PROFIT_WATCH', f'止盈观察（盈利{pnl*100:.1f}%，暂无卖出信号）'

    # === 6. 预警但不卖出 ===
    if reasons:
        return 'WARN', ' | '.join(reasons)

    return 'HOLD', '持有中（无卖出信号）'


# ============================================================
# 新建仓（v2：次日开盘价入场，只取buy_signals）
# ============================================================
def get_next_trading_day(date_str):
    """获取下一个交易日（简单版：跳过周末）"""
    dt = datetime.datetime.strptime(date_str, '%Y-%m-%d')
    next_dt = dt + datetime.timedelta(days=1)
    while next_dt.weekday() >= 5:  # 周六周日
        next_dt += datetime.timedelta(days=1)
    return next_dt.strftime('%Y-%m-%d')

def add_new_positions(agent2_msg, positions_data, cfg):
    """
    将Agent2发来的买入信号加入持仓
    v2改动：
    1. 只从 buy_signals 取（不取全部 timing_results）
    2. buy_date = 信号日+1（次日）
    3. buy_price = 次日开盘价（需获取）
    """
    added = []
    signal_date = agent2_msg.get('date', datetime.datetime.now().strftime('%Y-%m-%d'))
    next_day = get_next_trading_day(signal_date)

    # v2: 只取 buy_signals（Agent2精选的）
    buy_list = agent2_msg.get('buy_signals', [])
    if not buy_list:
        # 兼容旧格式
        buy_list = agent2_msg.get('buy_list', [])

    # 收集需要获取开盘价的代码
    codes_to_fetch = []
    for item in buy_list:
        code = str(item.get('code', item.get('symbol', ''))).zfill(6)
        codes_to_fetch.append(code)

    # 批量获取实时行情（包含开盘价）
    realtime = fetch_realtime_prices(codes_to_fetch) if codes_to_fetch else {}

    for item in buy_list:
        code = str(item.get('code', item.get('symbol', ''))).zfill(6)
        name = item.get('name', '')

        # 去重
        if any(p['code'] == code and p['status'] in ('HOLDING', 'WARNING') for p in positions_data['positions']):
            print(f"  ⚠️ {code} {name} 已在持仓中，跳过")
            continue

        # 获取次日开盘价作为入场价
        buy_price = 0
        rt = realtime.get(code, {})
        if rt and rt.get('open', 0) > 0:
            buy_price = rt['open']
        elif item.get('price', 0) > 0:
            # fallback: 用信号日收盘价
            buy_price = item['price']
            print(f"  ⚠️ {code} {name} 无法获取次日开盘价，使用信号日收盘价 {buy_price:.2f}")

        score = item.get('score', item.get('rating', 0))

        pos = {
            'code': code,
            'name': name,
            'buy_date': next_day,  # v2: 次日入场
            'buy_price': buy_price,
            'rating_at_buy': score,
            'stop_loss_line': round(buy_price * cfg['stop_loss']['stop_pct'], 2),
            'warning_line': round(buy_price * cfg['stop_loss']['warn_pct'], 2),
            'status': 'HOLDING',
            'current_price': buy_price,
            'pnl_pct': 0.0,
            'pnl_amount': 0.0,
            'last_check': '',
            'sell_reason': '',
            'signals': item.get('signals', item.get('reason', '')),
            'daily_change': 0.0,
            'market_sector': item.get('sector', ''),
            # v2: 跟随止盈相关
            'follow_tp_active': False,
            'follow_tp_steps': 0,
            'follow_tp_last_trigger': 0.0,  # 上次减仓时的盈亏%
        }
        positions_data['positions'].append(pos)
        added.append(pos)
        print(f"  ✅ 加入持仓: {code} {name} @ {buy_price:.2f} (入场日={next_day}, 评分={score})")

    return positions_data, added


# ============================================================
# 更新持仓状态（v2：含跟随止盈、顶背离）
# ============================================================
def update_positions(positions_data, cfg, date_str):
    """更新所有持仓状态"""
    updated = []

    # 批量获取实时价格
    holding_codes = [p['code'] for p in positions_data.get('positions', []) if p['status'] in ('HOLDING', 'WARNING')]
    realtime = fetch_realtime_prices(holding_codes) if holding_codes else {}

    for pos in positions_data.get('positions', []):
        code = pos['code']
        name = pos['name']
        buy_price = pos['buy_price']
        status = pos['status']

        if status not in ('HOLDING', 'WARNING'):
            updated.append(pos)
            continue

        # 获取实时价格
        rt = realtime.get(code, {})
        if rt and rt.get('current', 0) > 0:
            current_price = rt['current']
        else:
            print(f"  ⚠️ {code} {name}: 无法获取最新价")
            updated.append(pos)
            continue

        pnl_pct = (current_price - buy_price) / buy_price * 100
        pnl_amount = current_price - buy_price

        # 获取K线数据用于技术指标
        kline_data, source = fetch_klines(code)
        closes = []
        highs = []
        lows = []
        if kline_data:
            for bar in kline_data[-60:]:  # 最近60根
                if isinstance(bar, dict):
                    closes.append(float(bar.get('close', bar.get('收盘', 0))))
                    highs.append(float(bar.get('high', bar.get('最高', 0))))
                    lows.append(float(bar.get('low', bar.get('最低', 0))))
                elif isinstance(bar, (list, tuple)):
                    closes.append(float(bar[4]) if len(bar) > 4 else 0)
                    highs.append(float(bar[3]) if len(bar) > 3 else 0)
                    lows.append(float(bar[5]) if len(bar) > 5 else 0)

        # 卖出信号检测
        if len(closes) >= 20:
            action, reason = check_sell_signal(
                closes, highs, lows, buy_price, cfg,
                rating_at_buy=pos.get('rating_at_buy', 0)
            )
        else:
            action = 'HOLD'
            reason = '数据不足，无法计算技术指标'

        # 更新持仓信息
        pos['current_price'] = current_price
        pos['pnl_pct'] = round(pnl_pct, 2)
        pos['pnl_amount'] = round(pnl_amount, 2)
        pos['last_check'] = date_str
        pos['sell_reason'] = reason

        # 状态流转
        if action == 'SELL':
            pos['status'] = 'SOLD'
            pos['sell_date'] = date_str
            pos['sell_price'] = current_price
            print(f"  🔴 {code} {name}: 卖出！价格={current_price:.2f}, 盈亏={pnl_pct:+.2f}%, 原因={reason}")
        elif action == 'FOLLOW_TP':
            # v2: 跟随止盈
            tp_cfg = cfg.get('take_profit', {})
            step = tp_cfg.get('follow_tp_step', 0.05)
            start = tp_cfg.get('follow_tp_start', 0.30)
            sell_ratio = tp_cfg.get('follow_tp_sell_ratio', 0.50)
            steps_above = int((pnl_pct/100 - start) / step)
            pos['status'] = 'FOLLOW_TP'
            pos['follow_tp_active'] = True
            pos['follow_tp_steps'] = steps_above + 1
            pos['follow_tp_last_trigger'] = round(pnl_pct, 2)
            print(f"  🟡 {code} {name}: 跟随止盈！价格={current_price:.2f}, 盈亏={pnl_pct:+.2f}%, 第{steps_above+1}次减仓{sell_ratio*100:.0f}%, 原因={reason}")
        elif action == 'TAKE_PROFIT_WATCH':
            pos['status'] = 'TP_WATCH'
            print(f"  🟠 {code} {name}: 止盈观察 价格={current_price:.2f}, 盈亏={pnl_pct:+.2f}%, 原因={reason}")
        elif action == 'WARN':
            pos['status'] = 'WARNING'
            print(f"  ⚠️ {code} {name}: {current_price:.2f} ({pnl_pct:+.2f}%) — {reason}")
        else:
            emoji = '🟢' if pnl_pct >= 0 else '🔴'
            pos['status'] = 'HOLDING'
            print(f"  {emoji} {code} {name}: {current_price:.2f} ({pnl_pct:+.2f}%) — {reason}")

        updated.append(pos)
        time.sleep(0.1)

    positions_data['positions'] = updated
    # 移除已卖出的到 history
    new_history = [p for p in updated if p.get('status') == 'SOLD']
    positions_data['positions'] = [p for p in updated if p.get('status') != 'SOLD']
    positions_data.setdefault('history', []).extend(new_history)

    return positions_data


# ============================================================
# 报告生成（v2：含跟随止盈列）
# ============================================================
def generate_position_report(positions_data, date_str):
    """生成持仓跟踪报告"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "持仓总览"

    header_fill = PatternFill("solid", fgColor="366092")
    header_font = Font(bold=True, color="FFFFFF")
    red_font = Font(color="C00000")
    green_font = Font(color="00B050")
    orange_font = Font(color="FF8C00", bold=True)
    border = Border(left=Side(style='thin'), right=Side(style='thin'),
                   top=Side(style='thin'), bottom=Side(style='thin'))

    # 标题
    ws.merge_cells('A1:N1')
    ws['A1'] = f"持仓跟踪报告 {date_str}（v2 跟随止盈版）"
    ws['A1'].font = Font(bold=True, size=14)
    ws['A1'].fill = header_fill
    ws['A1'].alignment = Alignment(horizontal='center')
    ws['A1'].font = Font(bold=True, size=14, color="FFFFFF")

    # 表头
    headers = ['代码','名称','买入日期','买入价','当前价','盈亏%','盈亏额',
               '状态','止损线','预警线','评分(买入时)','信号','最后检查','卖出原因']
    col_widths = [10, 12, 12, 10, 10, 10, 10, 12, 10, 10, 10, 20, 12, 30]
    for col, (h, w) in enumerate(zip(headers, col_widths), 1):
        c = ws.cell(row=3, column=col, value=h)
        c.font = header_font
        c.fill = header_fill
        c.border = border
        c.alignment = Alignment(horizontal='center')
        ws.column_dimensions[chr(64+col)].width = w

    # 状态颜色映射
    status_fills = {
        'HOLDING': None,
        'WARNING': PatternFill("solid", fgColor="FFF2CC"),
        'TP_WATCH': PatternFill("solid", fgColor="E2EFDA"),
        'FOLLOW_TP': PatternFill("solid", fgColor="FCE4D6"),
        'SOLD': PatternFill("solid", fgColor="F2F2F2"),
    }

    row_idx = 4
    for pos in positions_data.get('positions', []):
        status = pos.get('status', 'HOLDING')
        row = [
            pos['code'], pos['name'], pos.get('buy_date', ''), pos['buy_price'],
            pos.get('current_price', ''), f"{pos.get('pnl_pct', 0):+.2f}%",
            f"{pos.get('pnl_amount', 0):+.2f}", status,
            pos.get('stop_loss_line', ''), pos.get('warning_line', ''),
            pos.get('rating_at_buy', ''), pos.get('signals', ''),
            pos.get('last_check', ''), pos.get('sell_reason', '')
        ]
        row_fill = status_fills.get(status)
        for col_idx, val in enumerate(row, 1):
            c = ws.cell(row=row_idx, column=col_idx, value=val)
            c.border = border
            if row_fill and col_idx == 8:
                c.fill = row_fill
            if col_idx == 6 and isinstance(val, str):
                num = float(val.replace('%','').replace('+',''))
                c.font = green_font if num >= 0 else red_font
            if col_idx == 7 and isinstance(val, str):
                num = float(val.replace('+',''))
                c.font = green_font if num >= 0 else red_font
        row_idx += 1

    # Sheet 2: 风险提示
    ws2 = wb.create_sheet("风险提示")
    ws2['A1'] = "风险提示"
    ws2['A1'].font = Font(bold=True, size=12)
    risk_headers = ['代码','名称','状态','当前价','盈亏%','预警线','止损线','卖出原因']
    for col, h in enumerate(risk_headers, 1):
        c = ws2.cell(row=2, column=col, value=h)
        c.font = header_font
        c.fill = PatternFill("solid", fgColor="C00000")
        c.border = border

    r_idx = 3
    for pos in positions_data.get('positions', []):
        if pos.get('status') in ('WARNING', 'TP_WATCH', 'FOLLOW_TP'):
            row = [pos['code'], pos['name'], pos['status'],
                   pos.get('current_price', ''), f"{pos.get('pnl_pct', 0):+.2f}%",
                   pos.get('warning_line', ''), pos.get('stop_loss_line', ''),
                   pos.get('sell_reason', '')]
            for col_idx, val in enumerate(row, 1):
                c = ws2.cell(row=r_idx, column=col_idx, value=val)
                c.border = border
            r_idx += 1

    # Sheet 3: 已卖出复盘
    if positions_data.get('history'):
        ws3 = wb.create_sheet("已卖出复盘")
        h3 = ['代码','名称','买入日期','买入价','卖出日期','卖出价','盈亏%','卖出原因']
        for col, h in enumerate(h3, 1):
            c = ws3.cell(row=1, column=col, value=h)
            c.font = header_font
            c.fill = PatternFill("solid", fgColor="C00000")
            c.border = border
        for h_idx, pos in enumerate(positions_data['history'], 2):
            pnl = ((pos.get('sell_price', 0) - pos['buy_price']) / pos['buy_price'] * 100) if pos['buy_price'] else 0
            row = [pos['code'], pos['name'], pos.get('buy_date', ''), pos['buy_price'],
                    pos.get('sell_date', ''), pos.get('sell_price', ''),
                    f"{pnl:+.2f}%", pos.get('sell_reason', '')]
            for col_idx, val in enumerate(row, 1):
                c = ws3.cell(row=h_idx, column=col_idx, value=val)
                c.border = border

    out_path = os.path.join(BASE, 'output', 'positions', f'持仓跟踪_{date_str}.xlsx')
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    wb.save(out_path)
    print(f"✅ 持仓报告已生成: {out_path}")
    return out_path


# ============================================================
# Agent2消息检查
# ============================================================
def check_agent2_message():
    """检查Agent2发来的买入信号"""
    if not os.path.exists(MSG_DIR):
        return None
    for fn in sorted(os.listdir(MSG_DIR), reverse=True):
        if fn.endswith('_agent2_to_agent3.json'):
            with open(os.path.join(MSG_DIR, fn), 'r', encoding='utf-8') as f:
                return json.load(f)
    return None


# ============================================================
# 主入口
# ============================================================
if __name__ == '__main__':
    date_str = datetime.datetime.now().strftime('%Y-%m-%d')

    print(f"{'='*60}")
    print(f"  Agent 3 - 持仓跟踪专员 (v2 跟随止盈版)")
    print(f"  执行时间: {date_str}")
    print(f"{'='*60}")

    cfg = load_config()
    positions_data = load_positions()

    # 检查Agent2的消息（买入信号）
    agent2_msg = check_agent2_message()
    if agent2_msg:
        buy_signals = agent2_msg.get('buy_signals', agent2_msg.get('buy_list', []))
        print(f"✅ 收到Agent2消息: {len(buy_signals)} 只买入信号")
        positions_data, added = add_new_positions(agent2_msg, positions_data, cfg)
        print(f"  新增持仓: {len(added)} 只（次日开盘价入场）")
    else:
        print("ℹ️ 未收到Agent2新消息")

    # 更新持仓状态
    holding_count = len([p for p in positions_data.get('positions', []) if p['status'] in ('HOLDING', 'WARNING', 'TP_WATCH', 'FOLLOW_TP')])
    print(f"\n正在检查持仓状态（{holding_count} 只持有中）...")

    positions_data = update_positions(positions_data, cfg, date_str)

    # 计算汇总
    positions = positions_data.get('positions', [])
    holding = [p for p in positions if p['status'] in ('HOLDING', 'WARNING', 'TP_WATCH', 'FOLLOW_TP')]
    avg_pnl = sum(p.get('pnl_pct', 0) for p in holding) / len(holding) if holding else 0

    positions_data['summary'] = {
        'total_positions': len(holding),
        'holding_positions': len([p for p in holding if p['status'] == 'HOLDING']),
        'warning_positions': len([p for p in holding if p['status'] == 'WARNING']),
        'tp_watch_positions': len([p for p in holding if p['status'] == 'TP_WATCH']),
        'follow_tp_positions': len([p for p in holding if p['status'] == 'FOLLOW_TP']),
        'sold_positions': len(positions_data.get('history', [])),
        'avg_pnl_pct': round(avg_pnl, 2),
        'last_updated': f"{date_str} 15:35"
    }

    # 保存持仓状态
    save_positions(positions_data)

    # 生成报告
    report_path = generate_position_report(positions_data, date_str)

    print(f"\n{'='*60}")
    print(f"  Agent 3 任务完成 (v2)")
    print(f"  持有中: {positions_data['summary']['holding_positions']} 只")
    print(f"  预警: {positions_data['summary']['warning_positions']} 只")
    print(f"  止盈观察: {positions_data['summary']['tp_watch_positions']} 只")
    print(f"  跟随止盈: {positions_data['summary']['follow_tp_positions']} 只")
    print(f"  已卖出: {positions_data['summary']['sold_positions']} 只")
    print(f"  平均盈亏: {avg_pnl:+.2f}%")
    print(f"  报告: {report_path}")
    print(f"{'='*60}")
