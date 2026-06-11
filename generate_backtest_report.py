#!/usr/bin/env python3
"""生成择时策略回测报告 HTML"""
import pandas as pd
import json

OUTPUT_HTML = 'c:/Users/Administrator/WorkBuddy/20260428082847/output/backtest/回测报告_2026年1-6月.html'

df_equity = pd.read_csv('c:/Users/Administrator/WorkBuddy/20260428082847/output/backtest/equity_curve.csv')
df_trades = pd.read_csv('c:/Users/Administrator/WorkBuddy/20260428082847/output/backtest/trade_log.csv')
df_signals = pd.read_csv('c:/Users/Administrator/WorkBuddy/20260428082847/output/backtest/signal_stats.csv')

# Prep data
df_equity['date'] = pd.to_datetime(df_equity['date'])
df_trades['date'] = pd.to_datetime(df_trades['date'])
df_signals['date'] = pd.to_datetime(df_signals['date'])

INIT_CAPITAL = 1_000_000

# Key stats
sells = df_trades[df_trades['action'].isin(['SELL', 'SELL_FINAL'])].copy()
final_equity = df_equity['total'].iloc[-1]
total_return = (final_equity / INIT_CAPITAL - 1) * 100

# Max drawdown
equity_series = df_equity['total'].values
max_dd = 0
peak = equity_series[0]
dd_start = dd_end = None
peak_idx = 0
for i, v in enumerate(equity_series):
    if v > peak:
        peak = v
        peak_idx = i
    dd = (peak - v) / peak * 100
    if dd > max_dd:
        max_dd = dd
        dd_start = peak_idx
        dd_end = i

win_trades = sells[sells['return_pct'] > 0]
lose_trades = sells[sells['return_pct'] <= 0]
win_rate = len(win_trades) / len(sells) * 100 if len(sells) > 0 else 0
avg_win = win_trades['return_pct'].mean() if len(win_trades) > 0 else 0
avg_loss = lose_trades['return_pct'].mean() if len(lose_trades) > 0 else 0

# Monthly
df_equity['month'] = df_equity['date'].dt.to_period('M')
monthly = df_equity.groupby('month').agg(
    start=('total', 'first'),
    end=('total', 'last'),
    max_val=('total', 'max'),
    min_val=('total', 'min')
).reset_index()
monthly['return'] = ((monthly['end'] - monthly['start']) / monthly['start'] * 100).round(2)
monthly['max_dd'] = ((monthly['max_val'] - monthly['min_val']) / monthly['max_val'] * 100).round(2)

# Equity for chart
equity_dates = [d.strftime('%m/%d') for d in df_equity['date']]
equity_values = df_equity['total'].tolist()
equity_returns = df_equity['return_pct'].tolist()

# Top/Bottom trades
top5 = sells.nlargest(5, 'return_pct')
bottom5 = sells.nsmallest(5, 'return_pct')

# Monthly signal stats
df_signals['month'] = df_signals['date'].dt.to_period('M')
monthly_sig = df_signals.groupby('month').agg(
    signals_3a=('signals_3a', 'sum'),
    signals_2a=('signals_2a', 'sum'),
).reset_index()

# Buy trades by month
buy_trades = df_trades[df_trades['action'] == 'BUY']
buy_trades['month'] = buy_trades['date'].dt.to_period('M')
monthly_buys = buy_trades.groupby('month').size()

# Sell reasons breakdown
sell_reasons = {}
for _, r in sells.iterrows():
    reason = r['reason']
    # Simplify reason
    if '止损' in str(reason):
        key = '止损'
    elif '死叉' in str(reason):
        key = 'MA死叉'
    elif '止盈' in str(reason):
        key = '跟随止盈'
    elif '回测结束' in str(reason):
        key = '回测结束'
    else:
        key = str(reason)[:20]
    if key not in sell_reasons:
        sell_reasons[key] = {'count': 0, 'returns': []}
    sell_reasons[key]['count'] += 1
    sell_reasons[key]['returns'].append(r['return_pct'])

for k in sell_reasons:
    sell_reasons[k]['avg_ret'] = sum(sell_reasons[k]['returns']) / len(sell_reasons[k]['returns'])

# Signal type breakdown
for sig_type in ['3A', '2A']:
    sig_sells = sells[sells['signal_type'] == sig_type]
    st = f'sig_{sig_type}'
    sell_reasons[st] = {
        'count': len(sig_sells),
        'avg_ret': sig_sells['return_pct'].mean() if len(sig_sells) > 0 else 0,
        'win_rate': len(sig_sells[sig_sells['return_pct'] > 0]) / len(sig_sells) * 100 if len(sig_sells) > 0 else 0
    }

# Generate HTML
html = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>择时策略回测报告 2026年1月-6月</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ 
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
    background: #0f1923; color: #e0e0e0; line-height: 1.6;
    padding: 20px;
}}
.container {{ max-width: 1200px; margin: 0 auto; }}
.header {{
    text-align: center; padding: 30px 20px;
    border-bottom: 1px solid #2a3a4a; margin-bottom: 30px;
}}
.header h1 {{ font-size: 28px; color: #f0f0f0; margin-bottom: 8px; }}
.header .subtitle {{ color: #8899aa; font-size: 14px; }}

/* KPI Cards */
.kpi-grid {{
    display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 16px; margin-bottom: 30px;
}}
.kpi-card {{
    background: #162230; border-radius: 12px; padding: 20px;
    border: 1px solid #243447;
}}
.kpi-card .label {{ font-size: 12px; color: #8899aa; text-transform: uppercase; letter-spacing: 1px; }}
.kpi-card .value {{ font-size: 32px; font-weight: 700; margin: 4px 0; }}
.kpi-card .sub {{ font-size: 12px; color: #667788; }}
.kpi-card.positive .value {{ color: #ff4444; }}
.kpi-card.negative .value {{ color: #00aa55; }}
.kpi-card.neutral .value {{ color: #ffaa00; }}

/* Chart */
.chart-section {{
    background: #162230; border-radius: 12px; padding: 24px;
    border: 1px solid #243447; margin-bottom: 30px;
}}
.chart-section h2 {{ font-size: 18px; margin-bottom: 16px; color: #c0c8d0; }}
.chart-container {{ position: relative; height: 360px; }}

/* Tables */
.table-section {{
    background: #162230; border-radius: 12px; padding: 24px;
    border: 1px solid #243447; margin-bottom: 30px;
    overflow-x: auto;
}}
.table-section h2 {{ font-size: 18px; margin-bottom: 16px; color: #c0c8d0; }}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
th {{ 
    background: #1a2d3d; color: #8899aa; padding: 10px 12px;
    text-align: left; font-weight: 600; font-size: 12px;
    text-transform: uppercase; letter-spacing: 0.5px;
    border-bottom: 2px solid #243447;
}}
td {{ padding: 10px 12px; border-bottom: 1px solid #1a2d3d; }}
tr:hover {{ background: #1a2d3d; }}
.up {{ color: #ff4444; font-weight: 600; }}
.down {{ color: #00aa55; font-weight: 600; }}
.badge {{
    display: inline-block; padding: 2px 8px; border-radius: 4px;
    font-size: 11px; font-weight: 600;
}}
.badge-buy {{ background: rgba(255,68,68,0.2); color: #ff6666; }}
.badge-sell {{ background: rgba(0,170,85,0.2); color: #33cc77; }}
.badge-3a {{ background: rgba(255,170,0,0.2); color: #ffbb33; }}

/* Two column layout */
.two-col {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 20px;
    margin-bottom: 30px;
}}
@media (max-width: 768px) {{
    .two-col {{ grid-template-columns: 1fr; }}
    .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }}
}}

/* Summary box */
.summary-box {{
    background: linear-gradient(135deg, #1a2d3d 0%, #162230 100%);
    border: 1px solid #2a3a4a; border-radius: 12px;
    padding: 24px; margin-bottom: 30px;
}}
.summary-box p {{ margin-bottom: 8px; font-size: 14px; }}
.summary-box .highlight {{ color: #ff4444; font-weight: 700; }}
</style>
</head>
<body>
<div class="container">

<div class="header">
    <h1>📊 择时策略回测报告</h1>
    <div class="subtitle">回测期 2026-01-05 ~ 2026-06-11 | 股票池 352只 | 初始资金 ¥{INIT_CAPITAL:,}</div>
</div>

<!-- KPI Cards -->
<div class="kpi-grid">
    <div class="kpi-card positive">
        <div class="label">总收益率</div>
        <div class="value">{total_return:+.2f}%</div>
        <div class="sub">初始 ¥{INIT_CAPITAL:,} → 最终 ¥{final_equity:,.0f}</div>
    </div>
    <div class="kpi-card negative">
        <div class="label">最大回撤</div>
        <div class="value">{max_dd:.2f}%</div>
        <div class="sub">峰值 ¥{df_equity["total"].max():,.0f}</div>
    </div>
    <div class="kpi-card neutral">
        <div class="label">胜率</div>
        <div class="value">{win_rate:.1f}%</div>
        <div class="sub">{len(win_trades)}盈 / {len(lose_trades)}亏 / {len(sells)}笔</div>
    </div>
    <div class="kpi-card positive">
        <div class="label">盈亏比</div>
        <div class="value">{abs(avg_win/avg_loss):.2f}</div>
        <div class="sub">均盈 {avg_win:+.1f}% / 均亏 {avg_loss:.1f}%</div>
    </div>
    <div class="kpi-card neutral">
        <div class="label">累计信号</div>
        <div class="value">{df_signals['signals_3a'].sum() + df_signals['signals_2a'].sum():,}</div>
        <div class="sub">3A: {df_signals["signals_3a"].sum():,} / 2A: {df_signals["signals_2a"].sum():,}</div>
    </div>
</div>

<!-- Equity Curve -->
<div class="chart-section">
    <h2>📈 权益曲线</h2>
    <div class="chart-container">
        <canvas id="equityChart"></canvas>
    </div>
</div>

<!-- Monthly Returns -->
<div class="two-col">
    <div class="table-section" style="margin-bottom:0;">
        <h2>📅 月度表现</h2>
        <table>
            <thead><tr><th>月份</th><th>月初权益</th><th>月末权益</th><th>月收益</th><th>月内最大回撤</th></tr></thead>
            <tbody>
'''

for _, r in monthly.iterrows():
    ret_class = 'up' if r['return'] > 0 else 'down'
    html += f'<tr><td>{r["month"]}</td><td>¥{r["start"]:,.0f}</td><td>¥{r["end"]:,.0f}</td><td class="{ret_class}">{r["return"]:+.2f}%</td><td class="down">{r["max_dd"]:.2f}%</td></tr>\n'

html += '''
            </tbody>
        </table>
    </div>

    <div class="table-section" style="margin-bottom:0;">
        <h2>📡 月度信号统计</h2>
        <table>
            <thead><tr><th>月份</th><th>3A信号</th><th>2A信号</th><th>建仓数</th><th>信号/建仓比</th></tr></thead>
            <tbody>
'''

for _, r in monthly_sig.iterrows():
    m = str(r['month'])
    buys = monthly_buys.get(r['month'], 0)
    total_sig = r['signals_3a'] + r['signals_2a']
    ratio = f'{total_sig/buys:.0f}:1' if buys > 0 else '-'
    html += f'<tr><td>{m}</td><td>{r["signals_3a"]:,}</td><td>{r["signals_2a"]:,}</td><td>{buys}</td><td>{ratio}</td></tr>\n'

html += '''
            </tbody>
        </table>
    </div>
</div>

<!-- Top Winners -->
<div class="two-col">
    <div class="table-section" style="margin-bottom:0;">
        <h2>🏆 TOP5 盈利交易</h2>
        <table>
            <thead><tr><th>代码</th><th>名称</th><th>买入价</th><th>卖出价</th><th>收益率</th><th>卖出原因</th></tr></thead>
            <tbody>
'''

for _, r in top5.iterrows():
    html += f'<tr><td>{r["code"]}</td><td>{r["name"]}</td><td>¥{r["entry_price"]:.2f}</td><td>¥{r["price"]:.2f}</td><td class="up">+{r["return_pct"]:.1f}%</td><td><span class="badge badge-sell">{r["reason"]}</span></td></tr>\n'

html += '''
            </tbody>
        </table>
    </div>

    <div class="table-section" style="margin-bottom:0;">
        <h2>⚠️ TOP5 亏损交易</h2>
        <table>
            <thead><tr><th>代码</th><th>名称</th><th>买入价</th><th>卖出价</th><th>收益率</th><th>卖出原因</th></tr></thead>
            <tbody>
'''

for _, r in bottom5.iterrows():
    html += f'<tr><td>{r["code"]}</td><td>{r["name"]}</td><td>¥{r["entry_price"]:.2f}</td><td>¥{r["price"]:.2f}</td><td class="down">{r["return_pct"]:.1f}%</td><td><span class="badge badge-sell">{r["reason"]}</span></td></tr>\n'

html += '''
            </tbody>
        </table>
    </div>
</div>

<!-- Sell Reason Analysis -->
<div class="table-section">
    <h2>🔍 卖出原因分析</h2>
    <table>
        <thead><tr><th>卖出原因</th><th>笔数</th><th>占比</th><th>平均收益</th></tr></thead>
        <tbody>
'''

total_sells = len(sells)
for reason, data in sorted(sell_reasons.items(), key=lambda x: -x[1]['count']):
    if reason.startswith('sig_'):
        continue
    pct = data['count'] / total_sells * 100
    ret_class = 'up' if data['avg_ret'] > 0 else 'down'
    html += f'<tr><td>{reason}</td><td>{data["count"]}</td><td>{pct:.1f}%</td><td class="{ret_class}">{data["avg_ret"]:+.1f}%</td></tr>\n'

html += '''
            </tbody>
        </table>
    </div>
</div>

<!-- Trade Log -->
<div class="table-section">
    <h2>📋 完整交易记录</h2>
    <table style="font-size:12px;">
        <thead><tr>
            <th>日期</th><th>方向</th><th>代码</th><th>名称</th>
            <th>价格</th><th>买入价</th><th>收益率</th><th>信号</th><th>原因</th>
        </tr></thead>
        <tbody>
'''

for _, r in df_trades.iterrows():
    action = r['action']
    if action == 'BUY':
        badge = '<span class="badge badge-buy">买入</span>'
        ret_str = '-'
        entry_str = '-'
        sig_str = f'<span class="badge badge-3a">{r.get("signal_type","")} {r.get("score",""):.1f}</span>' if r.get('score') else ''
        reason_str = r.get('reason', '')
    else:
        badge = '<span class="badge badge-sell">卖出</span>'
        ret = r.get('return_pct', 0)
        ret_class = 'up' if ret > 0 else 'down'
        ret_str = f'<span class="{ret_class}">{ret:+.1f}%</span>'
        entry_str = f'¥{r.get("entry_price",0):.2f}'
        sig_str = f'<span class="badge badge-3a">{r.get("signal_type","")}</span>' if r.get('signal_type') else ''
        reason_str = r.get('reason', '')
    
    html += f'''<tr>
        <td>{r['date'].strftime('%m/%d') if hasattr(r['date'], 'strftime') else str(r['date'])[:10]}</td>
        <td>{badge}</td>
        <td>{r['code']}</td>
        <td>{r['name']}</td>
        <td>¥{r['price']:.2f}</td>
        <td>{entry_str}</td>
        <td>{ret_str}</td>
        <td>{sig_str}</td>
        <td style="max-width:200px;overflow:hidden;text-overflow:ellipsis;">{reason_str}</td>
    </tr>\n'''

html += '''
            </tbody>
        </table>
    </div>
</div>

<!-- Strategy Summary -->
<div class="summary-box">
    <h2 style="color:#c0c8d0; margin-bottom:12px;">📝 策略评估总结</h2>
'''

# Calculate summary metrics
peak_equity = df_equity['total'].max()
peak_return = (peak_equity / INIT_CAPITAL - 1) * 100
calmar = total_return / max_dd if max_dd > 0 else 0
final_positions = df_equity['n_positions'].iloc[-1]
avg_positions = df_equity['n_positions'].mean()

# Best/worst day
best_day = df_equity.loc[df_equity['return_pct'].diff().idxmax()] if len(df_equity) > 1 else None
worst_day = df_equity.loc[df_equity['return_pct'].diff().idxmin()] if len(df_equity) > 1 else None

# Current open positions (final row)
current_n = df_equity['n_positions'].iloc[-1]

html += f'''
    <p>📊 <strong>回测规模:</strong> 352只股票 × 104个交易日 = {352*104:,} 次日K扫描</p>
    <p>💰 <strong>收益特征:</strong> 最终收益率 <span class="highlight">{total_return:+.2f}%</span> | 峰值收益率 <span class="highlight">{peak_return:+.2f}%</span> | 最大回撤 {max_dd:.2f}% | Calmar比率 {calmar:.2f}</p>
    <p>🎯 <strong>交易风格:</strong> 低胜率({win_rate:.1f}%)高盈亏比({abs(avg_win/avg_loss):.2f})的趋势跟踪策略 | 60笔交易，平均每笔收益 {sells["return_pct"].mean():+.2f}%</p>
    <p>📈 <strong>资金效率:</strong> 平均持仓 {avg_positions:.1f}只 | 最大持仓10只 | 最终持仓{int(current_n)}只</p>
    <p>🔍 <strong>主要卖出原因:</strong> {', '.join([f'{k}({v["count"]}笔,均{v["avg_ret"]:+.1f}%)' for k,v in sorted(sell_reasons.items(), key=lambda x:-x[1]["count"]) if not k.startswith("sig_")][:3])}</p>
    <p>⚠️ <strong>注意事项:</strong> 回测假设以次日开盘价成交(无滑点)，手续费按0.1%双向计算。实盘中可能因滑点、涨停无法买入、跌停无法卖出等因素产生偏差。历史表现不代表未来收益。</p>
'''

html += '''
</div>

</div>

<script>
const ctx = document.getElementById('equityChart').getContext('2d');
'''

# Prepare chart data
equity_json = json.dumps(equity_values)
dates_json = json.dumps(equity_dates)

html += f'''
const equityData = {equity_json};
const dates = {dates_json};
const initCapital = {INIT_CAPITAL};

// Calculate drawdown
let peak = equityData[0];
const drawdown = equityData.map(v => {{
    if (v > peak) peak = v;
    return ((peak - v) / peak) * 100;
}});

new Chart(ctx, {{
    type: 'line',
    data: {{
        labels: dates,
        datasets: [{{
            label: '权益曲线',
            data: equityData,
            borderColor: '#ff4444',
            backgroundColor: 'rgba(255,68,68,0.05)',
            borderWidth: 2,
            fill: true,
            tension: 0.3,
            pointRadius: 0,
            yAxisID: 'y'
        }}, {{
            label: '回撤(%)',
            data: drawdown,
            borderColor: '#00aa55',
            backgroundColor: 'rgba(0,170,85,0.1)',
            borderWidth: 1.5,
            borderDash: [5, 3],
            fill: true,
            tension: 0.3,
            pointRadius: 0,
            yAxisID: 'y1'
        }}]
    }},
    options: {{
        responsive: true,
        maintainAspectRatio: false,
        interaction: {{
            intersect: false,
            mode: 'index'
        }},
        plugins: {{
            legend: {{
                labels: {{ color: '#8899aa', usePointStyle: true, padding: 20 }}
            }},
            tooltip: {{
                callbacks: {{
                    label: function(ctx) {{
                        if (ctx.datasetIndex === 0) {{
                            return '权益: ¥' + ctx.parsed.y.toLocaleString();
                        }} else {{
                            return '回撤: ' + ctx.parsed.y.toFixed(2) + '%';
                        }}
                    }}
                }}
            }}
        }},
        scales: {{
            x: {{
                ticks: {{ color: '#667788', maxTicksLimit: 15 }},
                grid: {{ color: '#1a2d3d' }}
            }},
            y: {{
                type: 'linear',
                position: 'left',
                ticks: {{ 
                    color: '#8899aa',
                    callback: v => '¥' + (v/10000).toFixed(0) + '万'
                }},
                grid: {{ color: '#1a2d3d' }}
            }},
            y1: {{
                type: 'linear',
                position: 'right',
                reverse: true,
                ticks: {{ 
                    color: '#00aa55',
                    callback: v => v.toFixed(1) + '%'
                }},
                grid: {{ display: false }},
                min: 0
            }}
        }}
    }}
}});
</script>
</body>
</html>'''

with open(OUTPUT_HTML, 'w', encoding='utf-8') as f:
    f.write(html)

print(f"报告已生成: {OUTPUT_HTML}")
print(f"文件大小: {len(html):,} 字符")
