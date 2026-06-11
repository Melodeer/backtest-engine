#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Agent 1 - 自选股管理专员
- 接收用户手动发送的自选股列表
- 保存为CSV格式（代码,名称）
- 按RPS分类（欧派标准 vs 非欧派标准）
- 触发Agent2执行择时扫描
- 每交易日15:05执行
"""
import sys, io, os, json, yaml, pandas as pd, time, datetime
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

BASE = os.path.dirname(os.path.abspath(__file__))
CFG_PATH = os.path.join(BASE, 'team_config.yaml')

def load_config():
    with open(CFG_PATH, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)

def save_watchlist(codes_names, out_path):
    """保存自选股列表为CSV"""
    df = pd.DataFrame(codes_names, columns=['代码', '名称'])
    # 补齐6位代码
    df['代码'] = df['代码'].astype(str).str.zfill(6)
    df.to_csv(out_path, index=False, encoding='utf-8-sig')
    print(f"✅ 自选股已保存: {out_path} ({len(df)}只)")
    return df

def classify_by_rps(codes, names_map, cfg):
    """按RPS250/120/50分类（需要K线数据，这里只做框架）"""
    print("正在按RPS分类自选股...")
    # 实际RPS计算由rps_filter.py完成
    # 这里只负责调用和分类结果汇总
    rps_output = os.path.join(BASE, 'output', 'RPS筛选结果.xlsx')
    if os.path.exists(rps_output):
        try:
            df_pass = pd.read_excel(rps_output, sheet_name='符合欧派标准')
            df_fail = pd.read_excel(rps_output, sheet_name='不符合欧派标准（建议剔除）')
            print(f"  符合欧派标准（RPS≥90）: {len(df_pass)} 只")
            print(f"  不符合标准: {len(df_fail)} 只")
            return df_pass['代码'].tolist(), df_fail['代码'].tolist()
        except Exception as e:
            print(f"  ⚠️ 读取RPS结果失败: {e}")
    else:
        print("  ⚠️ RPS筛选结果不存在，请先运行rps_filter.py")
    return [], []

def notify_agent2(cfg, watchlist_path, date_str):
    """通知Agent2：自选股已更新"""
    msg = {
        "from": "agent1",
        "to": "agent2",
        "type": "watchlist_updated",
        "date": date_str,
        "watchlist_path": watchlist_path,
        "timestamp": datetime.datetime.now().isoformat()
    }
    msg_path = os.path.join(BASE, 'output', 'agent_msgs', f'{date_str}_agent1_to_agent2.json')
    os.makedirs(os.path.dirname(msg_path), exist_ok=True)
    with open(msg_path, 'w', encoding='utf-8') as f:
        json.dump(msg, f, ensure_ascii=False, indent=2)
    print(f"✅ 已通知Agent2: {msg_path}")

def generate_watchlist_report(df, rps_pass, rps_fail, date_str):
    """生成自选股分类报告"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    
    wb = Workbook()
    ws = wb.active
    ws.title = "自选股分类"
    
    header_fill = PatternFill("solid", fgColor="366092")
    header_font = Font(bold=True, color="FFFFFF")
    
    ws['A1'] = f"自选股分类报告 {date_str}"
    ws['A1'].font = Font(bold=True, size=14)
    ws['A1'].fill = header_fill
    ws.merge_cells('A1:E1')
    
    headers = ['代码', '名称', 'RPS分类', '备注']
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=3, column=col, value=h)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal='center')
    
    pass_set = set(rps_pass)
    fail_set = set(rps_fail)
    for row_idx, (_, row) in enumerate(df.iterrows(), 4):
        code = str(row['代码']).zfill(6)
        name = row['名称']
        if code in pass_set:
            cls = '符合欧派标准'
        elif code in fail_set:
            cls = '不符合（建议剔除）'
        else:
            cls = '未分类'
        ws.cell(row=row_idx, column=1, value=code)
        ws.cell(row=row_idx, column=2, value=name)
        ws.cell(row=row_idx, column=3, value=cls)
    
    out_path = os.path.join(BASE, 'output', 'watchlist', f'自选股分类_{date_str}.xlsx')
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    wb.save(out_path)
    print(f"✅ 分类报告已生成: {out_path}")
    return out_path

# ===== 主流程 =====
if __name__ == '__main__':
    """
    使用方式：
    1. 用户手动发送自选股列表（格式：代码 名称，逗号或空格分隔）
    2. 或者从同花顺导出文件读取
    """
    date_str = datetime.datetime.now().strftime('%Y-%m-%d')
    cfg = load_config()
    
    print(f"{'='*60}")
    print(f"  Agent 1 - 自选股管理专员")
    print(f"  执行时间: {date_str} 15:05")
    print(f"{'='*60}")
    
    # 读取已有的自选股文件（由用户手动更新触发）
    watchlist_path = cfg['watchlist']['input']
    
    if not os.path.exists(watchlist_path):
        print(f"⚠️ 自选股文件不存在: {watchlist_path}")
        print("请将自选股列表发送至对话框，格式：")
        print("  代码1 名称1, 代码2 名称2 或 附上同花顺导出文件")
        sys.exit(1)
    
    df = pd.read_csv(watchlist_path, dtype={'代码': str})
    print(f"已读取自选股: {len(df)} 只")
    
    # RPS分类
    rps_pass, rps_fail = classify_by_rps(
        df['代码'].tolist(),
        dict(zip(df['代码'], df['名称'])),
        cfg
    )
    
    # 生成分类报告
    report_path = generate_watchlist_report(df, rps_pass, rps_fail, date_str)
    
    # 通知Agent2
    notify_agent2(cfg, watchlist_path, date_str)
    
    print(f"\n{'='*60}")
    print(f"  Agent 1 任务完成")
    print(f"  已通知Agent2执行择时扫描")
    print(f"{'='*60}")
