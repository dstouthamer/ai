"""GAQL-query's voor de export. Elke query krijgt een datumbereik via format()."""
from __future__ import annotations

from datetime import date, timedelta


def date_range_clause(days: int, today: date | None = None) -> str:
    """`segments.date BETWEEN '...' AND '...'` voor de afgelopen `days` dagen."""
    end = today or date.today()
    start = end - timedelta(days=days)
    return f"segments.date BETWEEN '{start.isoformat()}' AND '{end.isoformat()}'"


ACCOUNT = """
    SELECT customer.id, customer.descriptive_name, customer.currency_code,
           customer.time_zone
    FROM customer
"""

CAMPAIGNS = """
    SELECT campaign.id, campaign.name, campaign.status,
           campaign.advertising_channel_type, campaign.bidding_strategy_type,
           campaign_budget.amount_micros,
           metrics.impressions, metrics.clicks, metrics.cost_micros,
           metrics.conversions, metrics.conversions_value,
           metrics.search_impression_share, metrics.search_budget_lost_impression_share
    FROM campaign
    WHERE campaign.status != 'REMOVED' AND {date_range}
    ORDER BY metrics.cost_micros DESC
"""

AD_GROUPS = """
    SELECT campaign.name, ad_group.id, ad_group.name, ad_group.status,
           metrics.impressions, metrics.clicks, metrics.cost_micros,
           metrics.conversions
    FROM ad_group
    WHERE ad_group.status != 'REMOVED' AND {date_range}
    ORDER BY metrics.cost_micros DESC
"""

KEYWORDS = """
    SELECT campaign.name, ad_group.id, ad_group.name,
           ad_group_criterion.criterion_id, ad_group_criterion.keyword.text,
           ad_group_criterion.keyword.match_type, ad_group_criterion.status,
           ad_group_criterion.quality_info.quality_score,
           metrics.impressions, metrics.clicks, metrics.cost_micros,
           metrics.conversions
    FROM keyword_view
    WHERE ad_group_criterion.status != 'REMOVED' AND {date_range}
    ORDER BY metrics.cost_micros DESC
"""

SEARCH_TERMS = """
    SELECT campaign.name, ad_group.name, search_term_view.search_term,
           search_term_view.status,
           metrics.impressions, metrics.clicks, metrics.cost_micros,
           metrics.conversions
    FROM search_term_view
    WHERE {date_range}
    ORDER BY metrics.cost_micros DESC
"""

ADS = """
    SELECT campaign.name, ad_group.id, ad_group.name,
           ad_group_ad.ad.id, ad_group_ad.status, ad_group_ad.ad.type,
           ad_group_ad.ad_strength, ad_group_ad.ad.final_urls,
           ad_group_ad.ad.responsive_search_ad.headlines,
           ad_group_ad.ad.responsive_search_ad.descriptions,
           metrics.impressions, metrics.clicks, metrics.conversions
    FROM ad_group_ad
    WHERE ad_group_ad.status != 'REMOVED' AND {date_range}
    ORDER BY metrics.impressions DESC
"""

NEGATIVE_KEYWORDS = """
    SELECT campaign.id, campaign.name,
           campaign_criterion.criterion_id, campaign_criterion.keyword.text,
           campaign_criterion.keyword.match_type
    FROM campaign_criterion
    WHERE campaign_criterion.negative = TRUE
      AND campaign_criterion.type = 'KEYWORD'
      AND campaign.status != 'REMOVED'
"""

CONVERSION_ACTIONS = """
    SELECT conversion_action.id, conversion_action.name, conversion_action.type,
           conversion_action.category, conversion_action.status,
           conversion_action.primary_for_goal, conversion_action.counting_type
    FROM conversion_action
    WHERE conversion_action.status != 'REMOVED'
"""
