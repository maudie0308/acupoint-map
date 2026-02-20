import json
import random
import logging

class LLMClient:
    def __init__(self):
        self.logger = logging.getLogger("LLMClient")

    def generate_coarse_policy(self, market_summary):
        """
        Mock generation of coarse policy based on market summary.
        market_summary: dict with up_count, down_count, etc.
        """
        self.logger.info("Generating coarse policy (Mock)...")

        # Simple heuristic for mock response
        regime = "Risk On" if market_summary.get('up_count', 0) > market_summary.get('down_count', 0) else "Risk Off"

        policy = {
            "market_view": regime,
            "focus_sectors": ["TMT", "New Energy"] if regime == "Risk On" else ["Utilities", "Banking"],
            "avoid_sectors": ["Real Estate"],
            "risk_appetite": "High" if regime == "Risk On" else "Low"
        }
        return policy

    def generate_fine_rules(self, env_regime):
        """
        Mock generation of fine-tuning rules.
        """
        self.logger.info(f"Generating fine rules for {env_regime} (Mock)...")

        # Base weights
        weights = {
            "mainline_score": 0.2,
            "moneyflow_score": 0.2,
            "technical_score": 0.3,
            "sentiment_score": 0.1,
            "value_score": 0.1,
            "risk_score": 0.1
        }

        # Adjust based on regime
        if env_regime == 'risk_off':
            weights['value_score'] += 0.1
            weights['technical_score'] -= 0.1
            weights['risk_score'] += 0.1 # Penalty weight

        return weights

    def summarize_news(self, stock_news_map):
        """
        Mock news summarization for TopN stocks.
        stock_news_map: {ts_code: [news_item_dict, ...]}
        """
        self.logger.info(f"Summarizing news for {len(stock_news_map)} stocks (Mock)...")

        results = {}
        for code, news_list in stock_news_map.items():
            # Mock summary
            if not news_list:
                results[code] = {"titles": [], "score": 50, "summary": "No recent news."}
                continue

            titles = [n.get('title', 'No Title')[:20] for n in news_list[:3]]

            # Random sentiment for mock
            sentiment = random.choice([40, 50, 60, 80])

            results[code] = {
                "titles": titles,
                "score": sentiment,
                "summary": f"Recent news indicates mixed signals. {titles[0]}..."
            }
        return results
