import pandas as pd
import numpy as np
from config import MIN_PRICE, MAX_PRICE, AMOUNT_PERCENTILE_LOW, AMOUNT_PERCENTILE_HIGH, DEFAULT_WEIGHTS

class StrategyEngine:
    def __init__(self, snapshot_manager):
        self.sm = snapshot_manager

    def analyze_env(self, indices_data):
        """
        indices_data: dict of {ts_code: dataframe}
        Returns: regime ('risk_on', 'risk_off', 'neutral')
        """
        # Simple heuristic: if majority of indices are above MA60 -> risk_on
        # If below MA60 and volatility high -> risk_off
        score = 0
        for code, df in indices_data.items():
            if df.empty or len(df) < 60:
                continue
            current = df.iloc[-1]
            ma60 = df['close'].rolling(60).mean().iloc[-1]
            if current['close'] > ma60:
                score += 1
            else:
                score -= 1

        if score > 0:
            return 'risk_on'
        elif score < 0:
            return 'risk_off'
        else:
            return 'neutral'

    def market_breadth(self, daily_df):
        up = len(daily_df[daily_df['pct_chg'] > 0])
        down = len(daily_df[daily_df['pct_chg'] < 0])
        up_5 = len(daily_df[daily_df['pct_chg'] > 5])
        down_limit_approx = len(daily_df[daily_df['pct_chg'] < -9.5])

        return {
            "up_count": up,
            "down_count": down,
            "up_5_pct_count": up_5,
            "down_limit_count": down_limit_approx
        }

    def hard_filter(self, df, limit_df=None):
        """
        Filter stocks based on hard constraints.
        df: Merged dataframe of daily + basic
        limit_df: DataFrame from limit_list API (optional)
        """
        original_count = len(df)

        # 1. Remove ST
        if 'name' in df.columns:
            df = df[~df['name'].str.contains('ST', na=False, case=False)]

        # 2. Price Range
        df = df[(df['close'] >= MIN_PRICE) & (df['close'] <= MAX_PRICE)]

        # 3. Limit Up/Down
        if limit_df is not None and not limit_df.empty:
            # limit_df usually has ts_code, trade_date, limit_type (U/D)
            # Filter out those in limit_list
            limit_codes = limit_df['ts_code'].tolist()
            df = df[~df['ts_code'].isin(limit_codes)]
        else:
            # Fallback approximation
            # Approx Limit Up: > 9.5% and Close == High (Roughly)
            # Approx Limit Down: < -9.5% and Close == Low
            # Note: This is loose. 20% for KC/CY.
            # We can use a simpler heuristic: don't buy if pct_chg > 9.8 (likely limit)
            mask_up = (df['pct_chg'] > 9.8) & (df['close'] == df['high'])
            mask_down = (df['pct_chg'] < -9.8) & (df['close'] == df['low'])
            df = df[~(mask_up | mask_down)]

        # 4. Amount Percentile
        # Calculate percentiles
        p_low = df['amount'].quantile(AMOUNT_PERCENTILE_LOW)
        p_high = df['amount'].quantile(AMOUNT_PERCENTILE_HIGH)

        # We keep "potential candidates" (P40-P60) + "target" (>= P60)
        # But for 'pre_candidates', we need to decide.
        # The prompt says: "Amount threshold use percentile... e.g. amount >= P60 (and keep P40-P60 as latent)"
        # Let's keep >= P40 for now, and flag them.
        df = df[df['amount'] >= p_low]

        filtered_count = len(df)
        self.sm.logger.info(f"Hard filter: {original_count} -> {filtered_count}")
        return df

    def calculate_industry_strength(self, df):
        if 'industry' not in df.columns:
            return {}

        # Avg pct_chg by industry
        ind_stats = df.groupby('industry')['pct_chg'].mean().sort_values(ascending=False)
        return ind_stats.to_dict()

    def calc_technicals_batch(self, history_df):
        """
        Calculate technical indicators for a batch of stocks using history.
        history_df: DataFrame containing historical daily data for multiple stocks.
        Returns: DataFrame with latest technical indicators per stock.
        """
        if history_df.empty:
            return pd.DataFrame()

        # Sort by date
        history_df = history_df.sort_values(['ts_code', 'trade_date'])

        # Calculate indicators per stock
        # We use groupby and apply, or just simple vectorization if we assume aligned dates (hard).
        # Groupby is safer.

        results = []
        for code, group in history_df.groupby('ts_code'):
            if len(group) < 20:
                continue

            last_row = group.iloc[-1].copy()

            # MA
            ma5 = group['close'].rolling(5).mean().iloc[-1]
            ma10 = group['close'].rolling(10).mean().iloc[-1]
            ma20 = group['close'].rolling(20).mean().iloc[-1]
            ma60 = group['close'].rolling(60).mean().iloc[-1]

            last_row['ma5'] = ma5
            last_row['ma10'] = ma10
            last_row['ma20'] = ma20
            last_row['ma60'] = ma60

            # Simple score: 5 > 10 > 20
            tech_score = 50
            if ma5 > ma10 > ma20:
                tech_score += 20
            if group['close'].iloc[-1] > ma60:
                tech_score += 10

            # Cross: MA5 crosses MA20
            if len(group) >= 2:
                prev_ma5 = group['close'].rolling(5).mean().iloc[-2]
                prev_ma20 = group['close'].rolling(20).mean().iloc[-2]
                if prev_ma5 <= prev_ma20 and ma5 > ma20:
                    tech_score += 10

            last_row['technical_score'] = min(100, tech_score)
            results.append(last_row)

        if results:
            return pd.DataFrame(results)[['ts_code', 'technical_score', 'ma5', 'ma10', 'ma20', 'ma60']]
        return pd.DataFrame()

    def score_candidates(self, df, weights=DEFAULT_WEIGHTS):
        """
        df: DataFrame with all signals and indicators computed.
        """
        # Ensure columns exist, fill 0 if not
        req_cols = ['mainline_score', 'moneyflow_score', 'technical_score',
                    'sentiment_score', 'value_score', 'risk_score']
        for col in req_cols:
            if col not in df.columns:
                df[col] = 50 # Default neutral

        total = 0
        reasons = []

        for cat, weight in weights.items():
            if cat in df.columns:
                total += df[cat] * weight

        df['total_score'] = total

        # Reasons generation (vectorized string ops usually messy, using apply)
        def make_reason(row):
            r = []
            if row.get('mainline_score', 0) > 70: r.append("Mainline Strong")
            if row.get('technical_score', 0) > 70: r.append("Tech Strong")
            if row.get('moneyflow_score', 0) > 70: r.append("Money Inflow")
            return "+".join(r)

        df['reasons'] = df.apply(make_reason, axis=1)
        return df

    def adjust_score(self, df, regime):
        # Adjust based on regime
        if regime == 'risk_on':
            # Boost tech and moneyflow
            df['adjusted_total_score'] = df['total_score'] * 1.1
        elif regime == 'risk_off':
             # Penalize high beta? Or boost low PE?
             # For simplicity, just reduce overall confidence or boost value
            df['adjusted_total_score'] = df['total_score'] * 0.9
        else:
            df['adjusted_total_score'] = df['total_score']

        return df
