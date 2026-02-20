import argparse
import pandas as pd
import numpy as np
import os
import json
import time
from datetime import datetime, timedelta
from config import *
from utils import SnapshotManager, get_latest_trade_date
from data_engine import DataEngine
from strategy import StrategyEngine
from llm_client import LLMClient

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--date', type=str, default=datetime.now().strftime('%Y%m%d'))
    parser.add_argument('--rebuild_cache', type=int, default=0)
    parser.add_argument('--topn_news', type=int, default=TOP_N_NEWS)
    args = parser.parse_args()

    # 1. Init Snapshot
    sm = SnapshotManager(args.date)

    # 2. Date Correction
    de = DataEngine(sm)
    trade_date = get_latest_trade_date(de.pro, args.date)
    sm.logger.info(f"Target Date: {args.date}, Trade Date: {trade_date}")
    de.set_date(trade_date)

    # 3. Data Fetching (Step 3)
    sm.data['pipeline_status'] = 'fetching_data'

    # Indices for Env Regime
    # Fetch a few major indices for the last 60 days to determine regime
    # We'll just fetch one for brevity in this run, or assume we have it.
    # For robust code, let's fetch 000001.SH history.
    end_dt = datetime.strptime(trade_date, '%Y%m%d')
    start_dt = (end_dt - timedelta(days=100)).strftime('%Y%m%d')
    index_df = de.get_index_daily(ts_code='000001.SH', start_date=start_dt, end_date=trade_date)

    # Stock Data
    stock_basic = de.get_stock_basic()
    daily = de.get_daily()
    daily_basic = de.get_daily_basic()
    moneyflow = de.get_moneyflow()
    limit_list = de.get_limit_list()

    if daily.empty or stock_basic.empty:
        sm.record_error("Main", "Daily or Basic data missing. Aborting.")
        sm.save(os.path.join(REPORTS_DIR, f"snapshot_{trade_date}.json"))
        return

    # 4. Merge Data
    # Merge daily with basic info
    df = pd.merge(daily, stock_basic[['ts_code', 'name', 'industry', 'list_date']], on='ts_code', how='left')
    df = pd.merge(df, daily_basic[['ts_code', 'turnover_rate', 'pe', 'pb', 'circ_mv', 'total_mv']], on='ts_code', how='left')
    if not moneyflow.empty:
        df = pd.merge(df, moneyflow[['ts_code', 'buy_sm_vol', 'sell_sm_vol', 'buy_md_vol', 'sell_md_vol',
                                     'buy_lg_vol', 'sell_lg_vol', 'buy_elg_vol', 'sell_elg_vol', 'net_mf_amount']],
                      on='ts_code', how='left')

    sm.logger.info(f"Merged Data Shape: {df.shape}")

    # 5. Env Regime & Market Analysis (Step 1, 2)
    se = StrategyEngine(sm)
    regime = se.analyze_env({'000001.SH': index_df})
    sm.logger.info(f"Environment Regime: {regime}")

    breadth = se.market_breadth(daily)
    sm.logger.info(f"Market Breadth: {breadth}")

    # 6. Hard Filter (Step 4)
    pre_candidates = se.hard_filter(df, limit_df=limit_list)
    sm.logger.info(f"Pre-candidates count: {len(pre_candidates)}")

    # Output Pre-candidates
    pre_candidates_path = os.path.join(DERIVED_DIR, f"trade_date={trade_date}", "pre_candidates.csv")
    os.makedirs(os.path.dirname(pre_candidates_path), exist_ok=True)
    pre_candidates.to_csv(pre_candidates_path, index=False)

    # 7. LLM Coarse Policy (Step 5)
    llm = LLMClient()
    coarse_policy = llm.generate_coarse_policy(breadth)

    # 8. Industry Grouping (Step 7)
    industry_strength = se.calculate_industry_strength(daily) # Use full daily for industry stats

    # 9. LLM Fine Rules (Step 8)
    fine_rules = llm.generate_fine_rules(regime)

    # 10. Technicals (Step 10)
    # Fetch history for calculation (Mocked for speed in this demo, but logic is present)
    # To enable real calculation:
    # 1. Fetch daily data for last N days (batch) or for pre_candidates (loop).
    # 2. Pass to se.calc_technicals_batch(history_df).

    # Example logic for real run (commented out to avoid 30+ API calls in demo):
    # dates = [d.strftime('%Y%m%d') for d in pd.date_range(end=trade_date, periods=30, freq='B')]
    # hist_list = []
    # for d in dates:
    #     try:
    #         # d_df = de._fetch_and_cache('daily', 'daily', trade_date=d) # Use internal method or exposed one
    #         # hist_list.append(d_df)
    #         pass
    #     except: pass
    # if hist_list:
    #     full_hist = pd.concat(hist_list)
    #     tech_scores = se.calc_technicals_batch(full_hist)
    #     pre_candidates = pd.merge(pre_candidates, tech_scores, on='ts_code', how='left')

    # Using placeholder for demo
    if 'technical_score' not in pre_candidates.columns:
        pre_candidates['technical_score'] = 50

    # 11. Scoring (Step 13)
    # Map some columns to scores
    # Moneyflow Score: based on net_mf_amount
    if 'net_mf_amount' in pre_candidates.columns:
        pre_candidates['moneyflow_score'] = pre_candidates['net_mf_amount'].rank(pct=True) * 100
    else:
        pre_candidates['moneyflow_score'] = 50

    # Value Score: based on PE
    pre_candidates['value_score'] = (1 / pre_candidates['pe']).rank(pct=True) * 100

    # Calculate Total Score
    candidates = se.score_candidates(pre_candidates, fine_rules)

    # 12. Adjustment (Step 15)
    candidates = se.adjust_score(candidates, regime)

    # 13. Sorting and Pools (Step 9)
    candidates = candidates.sort_values('adjusted_total_score', ascending=False)

    a_pool = candidates.head(A_POOL_SIZE)
    b_pool = candidates.iloc[A_POOL_SIZE:A_POOL_SIZE+B_POOL_SIZE]
    watch_pool = candidates.iloc[A_POOL_SIZE+B_POOL_SIZE:]

    # 14. News (Step 12)
    top_n_codes = a_pool['ts_code'].tolist()[:args.topn_news]
    # Mock news fetch
    # news_map = de.fetch_news(top_n_codes) # Need to implement fetch_news in DataEngine
    # For now, mock the input to LLM
    news_map = {code: [] for code in top_n_codes}
    news_summaries = llm.summarize_news(news_map)

    # 15. Report Generation (Step 3, 16)
    report_path = os.path.join(REPORTS_DIR, f"report_{trade_date}.md")
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(f"# Daily Report {trade_date}\n\n")
        f.write(f"## Environment\n- Regime: {regime}\n- Coarse Policy: {coarse_policy}\n\n")
        f.write(f"## Market Breadth\n- Up: {breadth['up_count']}\n- Down: {breadth['down_count']}\n\n")
        f.write(f"## Top Candidates (A Pool)\n")
        for i, row in a_pool.head(20).iterrows():
            summary = news_summaries.get(row['ts_code'], {}).get('summary', 'No news')
            f.write(f"{i+1}. **{row['name']}** ({row['ts_code']}) - Score: {row['adjusted_total_score']:.2f}\n")
            f.write(f"   - Reason: {row['reasons']}\n")
            f.write(f"   - News: {summary}\n\n")

    candidates_path = os.path.join(DERIVED_DIR, f"trade_date={trade_date}", "candidates.csv")
    candidates.to_csv(candidates_path, index=False)

    # 16. Snapshot Save
    sm.data['pipeline_status'] = 'completed'
    sm.save(os.path.join(REPORTS_DIR, f"snapshot_{trade_date}.json"))

    print("Pipeline Completed.")

if __name__ == "__main__":
    main()
