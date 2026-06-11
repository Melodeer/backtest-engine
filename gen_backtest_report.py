#!/usr/bin/env python3
"""生成择时回测HTML报告"""
import pandas as pd, json, os

OUTPUT_DIR = 'C:/Users/Administrator/WorkBuddy/20260428082847/output/backtest'

df_eq = pd.read_csv(f'{OUTPUT_DIR}/equity_curve.csv')
df_trades = pd.read_csv(f'{OUTPUT_DIR}/trade_log.csv')
df_signals = pd.read_csv(f'{OUTPUT_DIR}/signal_stats.csv')
with open(f'{OUTPUT_DIR}/backtest_stats.json','r',encoding='utf-8') as f:
    stats = json.load(f)

# 数据处理
sells = df_trades[df_trades['action'].isin(['SELL','SELL_FINAL'])].copy()
sells['return_pct'] = sells['return_pct'].round(2)
buys = df_trades[df_trades['action']=='BUY'].copy()

equity_dates = df_eq['date'].tolist()
equity_vals = df_eq['return_pct'].round(2).tolist()
pos_vals = df_eq['n_positions'].tolist()
sig_dates = df_signals['date'].tolist()
sig_3a = df_signals['signals_3a'].tolist()
sig_2a = df_signals['signals_2a'].tolist()

# 月度净值
df_eq['date_dt'] = pd.to_datetime(df_eq['date'])
df_eq['month'] = df_eq['date_dt'].dt.to_period('M').astype(str)
monthly = df_eq.groupby('month').agg(start=('total','first'), end=('total','last')).reset_index()
monthly['ret'] = ((monthly['end']/monthly['start']-1)*100).round(2)

# 月度交易统计
sells['month'] = pd.to_datetime(sells['date']).dt.to_period('M').astype(str)
month_trade = sells.groupby('month').agg(
    trades=('return_pct','count'),
    wins=('return_pct', lambda x: (x>0).sum()),
    avg_ret=('return_pct','mean')
).reset_index()
month_trade['win_rate'] = (month_trade['wins']/month_trade['trades']*100).round(1)
month_trade['avg_ret'] = month_trade['avg_ret'].round(2)

# 合并月度数据
month_data = monthly.merge(month_trade, on='month', how='left').fillna(0)

# 所有交易详情（用于表格）
trade_detail = sells.merge(buys[['code','date','score']].rename(columns={'date':'buy_date','score':'entry_score'}), on='code', how='left')
trade_detail = sells[['date','name','code','signal_type','return_pct','reason','entry_price']].copy()
trade_detail = trade_detail.sort_values('return_pct', ascending=False)

# Top盈利、亏损
top_wins = sells.nlargest(10, 'return_pct')
top_losses = sells.nsmallest(5, 'return_pct')

# 返回率分布
ret_bins = [-20,-15,-10,-8,-5,-2,0,2,5,10,20,30,50,120]
ret_labels = [f'{ret_bins[i]}%~{ret_bins[i+1]}%' for i in range(len(ret_bins)-1)]
ret_counts = pd.cut(sells['return_pct'], bins=ret_bins, labels=ret_labels).value_counts().sort_index()

# JSON序列化
def j(v):
    return json.dumps(v, ensure_ascii=False)

HTML = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>择时模型回测报告 2026.1-5</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family:'Microsoft YaHei',Arial,sans-serif; background:#0d1117; color:#e6edf3; min-height:100vh; }}
.header {{ background:linear-gradient(135deg,#1a1f2e 0%,#0d1117 100%); border-bottom:1px solid #21262d; padding:24px 32px; }}
.header h1 {{ font-size:24px; font-weight:700; color:#58a6ff; letter-spacing:1px; }}
.header .sub {{ color:#8b949e; font-size:13px; margin-top:6px; }}
.container {{ max-width:1400px; margin:0 auto; padding:24px 32px; }}
.kpi-grid {{ display:grid; grid-template-columns:repeat(4,1fr); gap:16px; margin-bottom:24px; }}
@media(max-width:900px) {{ .kpi-grid {{ grid-template-columns:repeat(2,1fr); }} }}
.kpi-card {{ background:#161b22; border:1px solid #21262d; border-radius:10px; padding:20px; text-align:center; transition:transform .2s; }}
.kpi-card:hover {{ transform:translateY(-2px); border-color:#58a6ff44; }}
.kpi-label {{ font-size:11px; color:#8b949e; text-transform:uppercase; letter-spacing:1px; margin-bottom:8px; }}
.kpi-value {{ font-size:28px; font-weight:700; }}
.kpi-sub {{ font-size:11px; color:#8b949e; margin-top:4px; }}
.green {{ color:#3fb950; }}
.red {{ color:#f85149; }}
.blue {{ color:#58a6ff; }}
.yellow {{ color:#d29922; }}
.orange {{ color:#e3b341; }}
.card {{ background:#161b22; border:1px solid #21262d; border-radius:10px; padding:20px; margin-bottom:20px; }}
.card-title {{ font-size:14px; font-weight:600; color:#c9d1d9; margin-bottom:16px; display:flex; align-items:center; gap:8px; }}
.card-title::before {{ content:''; display:inline-block; width:4px; height:16px; background:#58a6ff; border-radius:2px; }}
.chart-row {{ display:grid; grid-template-columns:2fr 1fr; gap:20px; margin-bottom:20px; }}
@media(max-width:1000px) {{ .chart-row {{ grid-template-columns:1fr; }} }}
canvas {{ max-height:300px; }}
table {{ width:100%; border-collapse:collapse; font-size:13px; }}
th {{ background:#21262d; color:#8b949e; padding:8px 12px; text-align:left; font-size:11px; text-transform:uppercase; letter-spacing:.5px; }}
td {{ padding:8px 12px; border-bottom:1px solid #21262d; }}
tr:hover td {{ background:#1c2128; }}
.badge {{ display:inline-block; padding:2px 8px; border-radius:10px; font-size:11px; font-weight:600; }}
.badge-3a {{ background:#58a6ff22; color:#58a6ff; border:1px solid #58a6ff44; }}
.badge-2a {{ background:#3fb95022; color:#3fb950; border:1px solid #3fb95044; }}
.signal-bar {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
.bar-item {{ background:#0d1117; border-radius:8px; padding:12px 16px; }}
.bar-label {{ font-size:11px; color:#8b949e; margin-bottom:6px; }}
.bar-track {{ height:8px; background:#21262d; border-radius:4px; overflow:hidden; }}
.bar-fill {{ height:100%; border-radius:4px; }}
.month-row {{ display:grid; grid-template-columns:repeat(5,1fr); gap:12px; }}
.month-card {{ background:#0d1117; border-radius:8px; padding:12px; text-align:center; border:1px solid #21262d; }}
.month-name {{ font-size:11px; color:#8b949e; margin-bottom:6px; }}
.month-ret {{ font-size:20px; font-weight:700; }}
.month-meta {{ font-size:10px; color:#8b949e; margin-top:4px; }}
.summary-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:20px; }}
@media(max-width:700px) {{ .summary-grid {{ grid-template-columns:1fr; }} }}
.stat-row {{ display:flex; justify-content:space-between; align-items:center; padding:8px 0; border-bottom:1px solid #21262d; }}
.stat-row:last-child {{ border-bottom:none; }}
.stat-label {{ font-size:13px; color:#8b949e; }}
.stat-val {{ font-size:13px; font-weight:600; }}
.section-sep {{ margin:8px 0; height:1px; background:#21262d; }}
</style>
</head>
<body>
<div class="header">
  <h1>📊 择时模型回测报告</h1>
  <div class="sub">
    回测区间：2026年1月5日 ~ 2026年5月29日 &nbsp;|&nbsp;
    股票池：RPS90自选股（353只）&nbsp;|&nbsp;
    策略：口袋支点 / N倍股低吸 / 顺向火车轨 / 右侧买点 &nbsp;|&nbsp;
    信号评级：2A（≥2.0）/ 3A（≥3.0）
  </div>
</div>

<div class="container">

<!-- KPI -->
<div class="kpi-grid">
  <div class="kpi-card">
    <div class="kpi-label">总收益率</div>
    <div class="kpi-value green">+{stats['final_return']:.2f}%</div>
    <div class="kpi-sub">初始100万 → {stats['final_equity']/10000:.1f}万</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">最大回撤</div>
    <div class="kpi-value {'red' if stats['max_drawdown']>10 else 'yellow'}">{stats['max_drawdown']:.2f}%</div>
    <div class="kpi-sub">回测期间最大浮亏</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">综合胜率</div>
    <div class="kpi-value {'green' if stats['win_rate']>=50 else 'orange'}">{stats['win_rate']:.1f}%</div>
    <div class="kpi-sub">{stats['win_trades']}盈/{stats['lose_trades']}亏 共{stats['total_trades']}笔</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">盈亏比</div>
    <div class="kpi-value blue">{abs(stats['avg_win']/stats['avg_loss']):.2f}x</div>
    <div class="kpi-sub">均盈{stats['avg_win']:.1f}% / 均亏{stats['avg_loss']:.1f}%</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">平均持仓天数</div>
    <div class="kpi-value blue">{stats['avg_hold_days']:.1f}天</div>
    <div class="kpi-sub">持仓换手周期</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">3A信号总数</div>
    <div class="kpi-value green">{int(stats['total_3a_signals']):,}</div>
    <div class="kpi-sub">日均 {stats['avg_daily_3a']:.1f} 只 | 实际买入{stats['3A_trades']}笔</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">最大单笔盈利</div>
    <div class="kpi-value green">+{stats['max_return']:.1f}%</div>
    <div class="kpi-sub">3A信号强势股</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">最大单笔亏损</div>
    <div class="kpi-value red">{stats['min_return']:.1f}%</div>
    <div class="kpi-sub">止损触发保护</div>
  </div>
</div>

<!-- 权益曲线 + 月度收益 -->
<div class="chart-row">
  <div class="card">
    <div class="card-title">净值曲线 & 持仓数</div>
    <canvas id="equityChart"></canvas>
  </div>
  <div class="card">
    <div class="card-title">月度收益率</div>
    <canvas id="monthChart"></canvas>
  </div>
</div>

<!-- 信号数量 -->
<div class="card">
  <div class="card-title">每日信号统计（2A / 3A）</div>
  <canvas id="signalChart" style="max-height:200px"></canvas>
</div>

<!-- 月度详情 -->
<div class="card">
  <div class="card-title">月度交易统计</div>
  <div class="month-row">
'''

for _, mr in month_data.iterrows():
    ret = mr['ret']
    ret_cls = 'green' if ret > 0 else ('red' if ret < 0 else 'blue')
    trades = int(mr.get('trades', 0))
    wr = mr.get('win_rate', 0)
    avg_r = mr.get('avg_ret', 0)
    HTML += f'''
    <div class="month-card">
      <div class="month-name">{mr['month']}</div>
      <div class="month-ret {ret_cls}">{"+" if ret>0 else ""}{ret:.2f}%</div>
      <div class="month-meta">交易{trades}笔 | 胜率{wr:.0f}% | 均收益{avg_r:+.1f}%</div>
    </div>'''

HTML += '''
  </div>
</div>

<!-- 信号分级详情 -->
<div class="summary-grid">
  <div class="card">
    <div class="card-title">3A 信号表现（≥3.0分）</div>
    <div class="stat-row"><span class="stat-label">成交笔数</span><span class="stat-val blue">''' + str(int(stats.get('3A_trades',0))) + '''</span></div>
    <div class="stat-row"><span class="stat-label">信号胜率</span><span class="stat-val ''' + ('green' if stats.get('3A_win_rate',0)>=50 else 'orange') + '''">''' + f"{stats.get('3A_win_rate',0):.1f}%" + '''</span></div>
    <div class="stat-row"><span class="stat-label">平均收益</span><span class="stat-val ''' + ('green' if stats.get('3A_avg_return',0)>0 else 'red') + '''">''' + f"{stats.get('3A_avg_return',0):+.2f}%" + '''</span></div>
    <div class="stat-row"><span class="stat-label">累计发出信号</span><span class="stat-val">''' + f"{int(stats.get('total_3a_signals',0)):,}" + '''</span></div>
    <div class="stat-row"><span class="stat-label">日均信号数</span><span class="stat-val">''' + f"{stats.get('avg_daily_3a',0):.1f}只" + '''</span></div>
  </div>
  <div class="card">
    <div class="card-title">2A 信号表现（2.0~3.0分）</div>
    <div class="stat-row"><span class="stat-label">成交笔数</span><span class="stat-val blue">''' + str(int(stats.get('2A_trades',0))) + '''</span></div>
    <div class="stat-row"><span class="stat-label">信号胜率</span><span class="stat-val">''' + f"{stats.get('2A_win_rate',0):.1f}%" + '''</span></div>
    <div class="stat-row"><span class="stat-label">平均收益</span><span class="stat-val">''' + f"{stats.get('2A_avg_return',0):+.2f}%" + '''</span></div>
    <div class="stat-row"><span class="stat-label">累计发出信号</span><span class="stat-val">''' + f"{int(stats.get('total_2a_signals',0)):,}" + '''</span></div>
    <div class="stat-row"><span class="stat-label">备注</span><span class="stat-val" style="color:#8b949e;font-size:11px;">持仓满时未执行买入</span></div>
  </div>
</div>

<!-- 收益分布 + 卖出原因 -->
<div class="chart-row">
  <div class="card">
    <div class="card-title">收益率分布（已平仓交易）</div>
    <canvas id="retDistChart"></canvas>
  </div>
  <div class="card">
    <div class="card-title">卖出触发原因</div>
    <canvas id="exitChart"></canvas>
  </div>
</div>

<!-- 最佳交易 -->
<div class="card">
  <div class="card-title">🏆 最佳10笔交易</div>
  <table>
    <thead><tr><th>#</th><th>股票</th><th>代码</th><th>信号</th><th>收益率</th><th>平仓原因</th></tr></thead>
    <tbody>
'''

for i, (_, row) in enumerate(sells.nlargest(10,'return_pct').iterrows(), 1):
    cls = 'green' if row['return_pct'] > 0 else 'red'
    badge = 'badge-3a' if row['signal_type'] == '3A' else 'badge-2a'
    HTML += f'''<tr>
      <td style="color:#8b949e">{i}</td>
      <td><b>{row['name']}</b></td>
      <td style="color:#8b949e">{row['code']}</td>
      <td><span class="badge {badge}">{row['signal_type']}</span></td>
      <td class="{cls}"><b>{"+" if row['return_pct']>0 else ""}{row['return_pct']:.2f}%</b></td>
      <td style="color:#8b949e;font-size:11px">{row['reason'][:30]}</td>
    </tr>'''

HTML += '''
    </tbody>
  </table>
</div>

<!-- 最差交易 -->
<div class="card">
  <div class="card-title">⚠️ 最差5笔交易（止损保护）</div>
  <table>
    <thead><tr><th>#</th><th>股票</th><th>代码</th><th>信号</th><th>收益率</th><th>平仓原因</th></tr></thead>
    <tbody>
'''

for i, (_, row) in enumerate(sells.nsmallest(5,'return_pct').iterrows(), 1):
    cls = 'red'
    badge = 'badge-3a' if row['signal_type'] == '3A' else 'badge-2a'
    HTML += f'''<tr>
      <td style="color:#8b949e">{i}</td>
      <td><b>{row['name']}</b></td>
      <td style="color:#8b949e">{row['code']}</td>
      <td><span class="badge {badge}">{row['signal_type']}</span></td>
      <td class="{cls}"><b>{row['return_pct']:.2f}%</b></td>
      <td style="color:#8b949e;font-size:11px">{row['reason'][:30]}</td>
    </tr>'''

HTML += '''
    </tbody>
  </table>
</div>

<!-- 全部交易明细 -->
<div class="card">
  <div class="card-title">📋 全部已平仓交易明细（按收益率排序）</div>
  <table>
    <thead><tr><th>平仓日</th><th>股票</th><th>代码</th><th>信号级别</th><th>买入价</th><th>收益率</th><th>平仓原因</th></tr></thead>
    <tbody>
'''

for _, row in trade_detail.iterrows():
    cls = 'green' if row['return_pct'] > 0 else 'red'
    badge = 'badge-3a' if row['signal_type'] == '3A' else 'badge-2a'
    HTML += f'''<tr>
      <td style="color:#8b949e">{row['date']}</td>
      <td><b>{row['name']}</b></td>
      <td style="color:#8b949e">{row['code']}</td>
      <td><span class="badge {badge}">{row['signal_type']}</span></td>
      <td>¥{row['entry_price']:.2f}</td>
      <td class="{cls}"><b>{"+" if row['return_pct']>0 else ""}{row['return_pct']:.2f}%</b></td>
      <td style="color:#8b949e;font-size:11px">{str(row['reason'])[:35]}</td>
    </tr>'''

# 收益分布数据
ret_dist_labels = list(ret_labels)
ret_dist_data = [int(ret_counts.get(l, 0)) for l in ret_labels]
ret_dist_colors = ['#f85149' if '-' in l else '#3fb950' for l in ret_labels]

# 卖出原因统计
exit_reason = sells['reason'].apply(lambda x: '止损' if '止损' in str(x) else ('MA死叉' if 'MA10死叉' in str(x) else ('跟随止盈' if '止盈' in str(x) else '回测结束'))).value_counts()
exit_labels = exit_reason.index.tolist()
exit_data = exit_reason.values.tolist()

# 月度数据
month_labels = month_data['month'].tolist()
month_rets = month_data['ret'].tolist()
month_colors = ['#3fb950' if r > 0 else '#f85149' for r in month_rets]

HTML += f'''
    </tbody>
  </table>
</div>

<div style="text-align:center;color:#8b949e;font-size:12px;margin:24px 0;">
  回测生成时间：2026-05-29 &nbsp;|&nbsp; 仅供参考，不构成投资建议
</div>

</div>

<script>
const eq_dates = {j(equity_dates)};
const eq_vals = {j(equity_vals)};
const pos_vals = {j(pos_vals)};
const sig_dates = {j(sig_dates)};
const sig_3a = {j(sig_3a)};
const sig_2a = {j(sig_2a)};
const month_labels = {j(month_labels)};
const month_rets = {j(month_rets)};
const month_colors = {j(month_colors)};
const ret_dist_labels = {j(ret_dist_labels)};
const ret_dist_data = {j(ret_dist_data)};
const ret_dist_colors = {j(ret_dist_colors)};
const exit_labels = {j(exit_labels)};
const exit_data = {j(exit_data)};

Chart.defaults.color = '#8b949e';
Chart.defaults.borderColor = '#21262d';

// 净值曲线
const equityCtx = document.getElementById('equityChart').getContext('2d');
new Chart(equityCtx, {{
  type: 'line',
  data: {{
    labels: eq_dates,
    datasets: [
      {{
        label: '累计收益率(%)',
        data: eq_vals,
        borderColor: '#58a6ff',
        backgroundColor: 'rgba(88,166,255,0.1)',
        borderWidth: 2,
        fill: true,
        pointRadius: 0,
        tension: 0.3,
        yAxisID: 'y'
      }},
      {{
        label: '持仓数量',
        data: pos_vals,
        borderColor: '#3fb950',
        borderWidth: 1.5,
        borderDash: [4,3],
        pointRadius: 0,
        fill: false,
        yAxisID: 'y2'
      }}
    ]
  }},
  options: {{
    responsive: true,
    interaction: {{ mode: 'index', intersect: false }},
    plugins: {{ legend: {{ position:'top', labels: {{ boxWidth:12, font:{{size:11}} }} }} }},
    scales: {{
      y: {{ position:'left', grid: {{ color:'#21262d' }}, ticks: {{ callback: v => v+'%' }} }},
      y2: {{ position:'right', grid: {{ drawOnChartArea:false }}, min:0, max:12, ticks: {{ stepSize:2 }} }}
    }}
  }}
}});

// 月度收益柱状图
const monthCtx = document.getElementById('monthChart').getContext('2d');
new Chart(monthCtx, {{
  type: 'bar',
  data: {{
    labels: month_labels.map(m => m.replace('2026-','')),
    datasets: [{{
      label: '月度收益率',
      data: month_rets,
      backgroundColor: month_colors,
      borderRadius: 4
    }}]
  }},
  options: {{
    responsive: true,
    plugins: {{ legend: {{ display:false }} }},
    scales: {{
      y: {{ grid: {{ color:'#21262d' }}, ticks: {{ callback: v => v+'%' }} }},
      x: {{ grid: {{ display:false }} }}
    }}
  }}
}});

// 信号统计
const signalCtx = document.getElementById('signalChart').getContext('2d');
new Chart(signalCtx, {{
  type: 'bar',
  data: {{
    labels: sig_dates,
    datasets: [
      {{
        label: '3A信号',
        data: sig_3a,
        backgroundColor: 'rgba(88,166,255,0.7)',
        stack: 'a'
      }},
      {{
        label: '2A信号',
        data: sig_2a,
        backgroundColor: 'rgba(63,185,80,0.7)',
        stack: 'a'
      }}
    ]
  }},
  options: {{
    responsive: true,
    plugins: {{ legend: {{ position:'top', labels:{{ boxWidth:12, font:{{size:11}} }} }} }},
    scales: {{
      y: {{ grid: {{ color:'#21262d' }}, stacked:true }},
      x: {{ grid: {{ display:false }}, stacked:true, ticks: {{ maxTicksLimit:12 }} }}
    }}
  }}
}});

// 收益分布
const retCtx = document.getElementById('retDistChart').getContext('2d');
new Chart(retCtx, {{
  type: 'bar',
  data: {{
    labels: ret_dist_labels,
    datasets: [{{
      label: '交易笔数',
      data: ret_dist_data,
      backgroundColor: ret_dist_colors,
      borderRadius: 3
    }}]
  }},
  options: {{
    responsive: true,
    plugins: {{ legend: {{ display:false }} }},
    scales: {{
      y: {{ grid: {{ color:'#21262d' }}, ticks: {{ stepSize:1 }} }},
      x: {{ grid: {{ display:false }}, ticks: {{ font:{{ size:9 }}, maxRotation:45 }} }}
    }}
  }}
}});

// 卖出原因饼图
const exitCtx = document.getElementById('exitChart').getContext('2d');
new Chart(exitCtx, {{
  type: 'doughnut',
  data: {{
    labels: exit_labels,
    datasets: [{{
      data: exit_data,
      backgroundColor: ['#f85149','#58a6ff','#3fb950','#e3b341'],
      borderWidth: 0,
      hoverOffset: 6
    }}]
  }},
  options: {{
    responsive: true,
    plugins: {{
      legend: {{ position:'bottom', labels:{{ boxWidth:12, font:{{size:11}} }} }},
      tooltip: {{ callbacks: {{ label: ctx => ctx.label+': '+ctx.parsed+'笔' }} }}
    }}
  }}
}});
</script>
</body>
</html>
'''

out_path = f'{OUTPUT_DIR}/回测报告_2026年1-5月.html'
with open(out_path, 'w', encoding='utf-8') as f:
    f.write(HTML)
print(f"报告已生成: {out_path}")
