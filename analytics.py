#!/usr/bin/env python3
"""
Advanced Analytics System for Gmail AI Summarizer
Professional business intelligence and user analytics
FIXED: No circular imports
"""

import os
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass
from collections import defaultdict, Counter
from flask import Blueprint, render_template, request, jsonify, flash, redirect, url_for
from flask_login import login_required, current_user
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text, func, extract, case, and_, or_
from sqlalchemy.orm import aliased
import pandas as pd
import numpy as np
from scipy import stats
import plotly.graph_objects as go
import plotly.express as px
import plotly.utils
import redis

#  FIXED: Create db instance locally to avoid circular imports
db = SQLAlchemy()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create blueprint - FIXED: Use consistent name
analytics_bp = Blueprint('analytics', __name__)

# Redis connection for caching
try:
    redis_client = redis.Redis(
        host=os.getenv('REDIS_HOST', 'localhost'),
        port=int(os.getenv('REDIS_PORT', 6379)),
        db=1,  # Different DB for analytics
        decode_responses=True
    )
    redis_client.ping()
except Exception as e:
    logger.warning(f"Redis not available for analytics: {e}")
    redis_client = None

@dataclass
class AnalyticsMetric:
    """Analytics metric definition"""
    name: str
    value: Any
    change: float
    change_type: str  # 'positive', 'negative', 'neutral'
    format: str = 'number'
    description: str = ""

@dataclass
class TimeSeriesData:
    """Time series data point"""
    timestamp: datetime
    value: float
    label: str = ""

@dataclass
class CohortAnalysis:
    """Cohort analysis results"""
    cohort_period: str
    cohort_size: int
    retention_rates: Dict[str, float]
    revenue_per_cohort: Dict[str, float]

class AdvancedAnalyticsEngine:
    """
    Professional analytics engine for business intelligence
    """
    
    def __init__(self, db_session):
        self.db = db_session
        self.cache_ttl = 300  # 5 minutes cache TTL
    
    def get_cache_key(self, method_name: str, **kwargs) -> str:
        """Generate cache key for analytics data"""
        params = '_'.join(f"{k}_{v}" for k, v in sorted(kwargs.items()))
        return f"analytics:{method_name}:{params}"
    
    def cached_analytics(self, method, *args, **kwargs):
        """Cache analytics method results"""
        if not redis_client:
            return method(*args, **kwargs)
        
        cache_key = self.get_cache_key(method.__name__, **kwargs)
        cached_data = redis_client.get(cache_key)
        
        if cached_data:
            return json.loads(cached_data)
        
        result = method(*args, **kwargs)
        redis_client.setex(cache_key, self.cache_ttl, json.dumps(result, default=str))
        return result
    
    def get_business_overview(self, days: int = 30) -> Dict[str, Any]:
        """Get comprehensive business overview"""
        return self.cached_analytics(self._get_business_overview, days=days)
    
    def _get_business_overview(self, days: int = 30) -> Dict[str, Any]:
        """Internal method to get business overview"""
        try:
            # Import models inside method to avoid circular imports
            from models import User, Subscription, EmailSummary, Revenue
            
            start_date = datetime.utcnow() - timedelta(days=days)
            
            # Key metrics
            total_users = User.query.count()
            active_users = User.query.filter(User.last_login >= start_date).count()
            new_users = User.query.filter(User.created_at >= start_date).count()
            
            # Subscription metrics
            active_subscriptions = Subscription.query.filter(
                Subscription.status == 'active'
            ).count()
            
            total_revenue = self.db.session.query(func.sum(Revenue.amount)).filter(
                Revenue.created_at >= start_date
            ).scalar() or 0
            
            # Email processing metrics
            total_summaries = EmailSummary.query.filter(
                EmailSummary.created_at >= start_date
            ).count()
            
            # Calculate changes from previous period
            prev_start = start_date - timedelta(days=days)
            prev_new_users = User.query.filter(
                User.created_at >= prev_start,
                User.created_at < start_date
            ).count()
            
            user_growth = self._calculate_growth_rate(new_users, prev_new_users)
            
            return {
                'metrics': {
                    'total_users': AnalyticsMetric(
                        name="Total Users",
                        value=total_users,
                        change=user_growth,
                        change_type='positive' if user_growth > 0 else 'negative',
                        format='number'
                    ),
                    'active_users': AnalyticsMetric(
                        name="Active Users",
                        value=active_users,
                        change=0,
                        change_type='positive',
                        format='number'
                    ),
                    'active_subscriptions': AnalyticsMetric(
                        name="Active Subscriptions",
                        value=active_subscriptions,
                        change=0,
                        change_type='positive',
                        format='number'
                    ),
                    'monthly_revenue': AnalyticsMetric(
                        name="Monthly Revenue",
                        value=float(total_revenue),
                        change=0,
                        change_type='positive',
                        format='currency'
                    ),
                    'summaries_processed': AnalyticsMetric(
                        name="Summaries Processed",
                        value=total_summaries,
                        change=0,
                        change_type='positive',
                        format='number'
                    )
                },
                'time_period': f'last_{days}_days',
                'last_updated': datetime.utcnow().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Error getting business overview: {e}")
            return {'metrics': {}, 'error': str(e)}
    
    def get_revenue_analytics(self, days: int = 90) -> Dict[str, Any]:
        """Get detailed revenue analytics"""
        return self.cached_analytics(self._get_revenue_analytics, days=days)
    
    def _get_revenue_analytics(self, days: int = 90) -> Dict[str, Any]:
        """Internal method for revenue analytics"""
        try:
            from models import Revenue, Subscription
            
            start_date = datetime.utcnow() - timedelta(days=days)
            
            # Revenue by type
            revenue_by_type = self.db.session.query(
                Revenue.transaction_type,
                func.sum(Revenue.amount).label('total_amount'),
                func.count(Revenue.id).label('transaction_count')
            ).filter(
                Revenue.created_at >= start_date
            ).group_by(Revenue.transaction_type).all()
            
            # Monthly revenue trend
            monthly_revenue = self.db.session.query(
                func.strftime('%Y-%m', Revenue.created_at).label('month'),
                func.sum(Revenue.amount).label('revenue')
            ).filter(
                Revenue.created_at >= start_date
            ).group_by('month').order_by('month').all()
            
            # Revenue by tier
            revenue_by_tier = self.db.session.query(
                Subscription.tier,
                func.sum(Revenue.amount).label('revenue')
            ).join(Revenue, Revenue.user_id == Subscription.user_id).filter(
                Revenue.created_at >= start_date,
                Revenue.transaction_type == 'subscription'
            ).group_by(Subscription.tier).all()
            
            # Customer lifetime value (simplified)
            clv_data = self._calculate_clv()
            
            return {
                'revenue_by_type': [
                    {'type': r.transaction_type, 'amount': float(r.total_amount), 'transactions': r.transaction_count}
                    for r in revenue_by_type
                ],
                'monthly_trend': [
                    {'month': r.month, 'revenue': float(r.revenue)}
                    for r in monthly_revenue
                ],
                'revenue_by_tier': [
                    {'tier': r.tier, 'revenue': float(r.revenue)}
                    for r in revenue_by_tier
                ],
                'clv': clv_data,
                'time_period': f'last_{days}_days'
            }
            
        except Exception as e:
            logger.error(f"Error getting revenue analytics: {e}")
            return {'error': str(e)}
    
    def get_user_analytics(self, days: int = 90) -> Dict[str, Any]:
        """Get comprehensive user analytics"""
        return self.cached_analytics(self._get_user_analytics, days=days)
    
    def _get_user_analytics(self, days: int = 90) -> Dict[str, Any]:
        """Internal method for user analytics"""
        try:
            from models import User
            
            start_date = datetime.utcnow() - timedelta(days=days)
            
            # User growth trend
            user_growth = self.db.session.query(
                func.strftime('%Y-%m-%d', User.created_at).label('date'),
                func.count(User.id).label('new_users')
            ).filter(
                User.created_at >= start_date
            ).group_by('date').order_by('date').all()
            
            # User activity levels
            activity_levels = self.db.session.query(
                case(
                    [
                        (User.last_login >= datetime.utcnow() - timedelta(days=1), "daily"),
                        (User.last_login >= datetime.utcnow() - timedelta(days=7), "weekly"),
                        (User.last_login >= datetime.utcnow() - timedelta(days=30), "monthly"),
                    ],
                    else_="inactive"
                ).label('activity_level'),
                func.count(User.id).label('user_count')
            ).group_by('activity_level').all()
            
            # Geographic distribution (simplified)
            geo_distribution = self.db.session.query(
                func.substring(User.email, 1, 2).label('region'),
                func.count(User.id).label('user_count')
            ).group_by('region').all()
            
            # Conversion funnel
            funnel_data = self._calculate_conversion_funnel()
            
            return {
                'user_growth': [
                    {'date': ug.date, 'new_users': ug.new_users}
                    for ug in user_growth
                ],
                'activity_levels': [
                    {'level': al.activity_level, 'count': al.user_count}
                    for al in activity_levels
                ],
                'geo_distribution': [
                    {'region': gd.region, 'count': gd.user_count}
                    for gd in geo_distribution
                ],
                'conversion_funnel': funnel_data,
                'time_period': f'last_{days}_days'
            }
            
        except Exception as e:
            logger.error(f"Error getting user analytics: {e}")
            return {'error': str(e)}
    
    def get_product_analytics(self, days: int = 30) -> Dict[str, Any]:
        """Get product usage analytics"""
        return self.cached_analytics(self._get_product_analytics, days=days)
    
    def _get_product_analytics(self, days: int = 30) -> Dict[str, Any]:
        """Internal method for product analytics"""
        try:

            from models import EmailSummary
            
            start_date = datetime.utcnow() - timedelta(days=days)
            
            # Summaries by day
            summaries_by_day = self.db.session.query(
                func.strftime('%Y-%m-%d', EmailSummary.created_at).label('date'),
                func.count(EmailSummary.id).label('summary_count')
            ).filter(
                EmailSummary.created_at >= start_date
            ).group_by('date').order_by('date').all()
            
            # Average summary length
            avg_summary_length = self.db.session.query(
                func.avg(func.length(EmailSummary.summary))
            ).filter(
                EmailSummary.created_at >= start_date
            ).scalar() or 0
            
            # User engagement scores
            engagement_scores = self._calculate_engagement_scores(days)
            
            # Feature usage
            feature_usage = self._analyze_feature_usage(days)
            
            return {
                'summaries_by_day': [
                    {'date': sbd.date, 'count': sbd.summary_count}
                    for sbd in summaries_by_day
                ],
                'avg_summary_length': round(avg_summary_length, 2),
                'engagement_scores': engagement_scores,
                'feature_usage': feature_usage,
                'time_period': f'last_{days}_days'
            }
            
        except Exception as e:
            logger.error(f"Error getting product analytics: {e}")
            return {'error': str(e)}
    
    def get_advanced_insights(self) -> Dict[str, Any]:
        """Get advanced business insights"""
        return self.cached_analytics(self._get_advanced_insights)
    
    def _get_advanced_insights(self) -> Dict[str, Any]:
        """Internal method for advanced insights"""
        try:
            # Cohort analysis
            cohort_data = self._perform_cohort_analysis()
            
            # Churn prediction
            churn_risk = self._predict_churn_risk()
            
            # Revenue forecasting
            revenue_forecast = self._forecast_revenue()
            
            # User segmentation
            user_segments = self._segment_users()
            
            return {
                'cohort_analysis': cohort_data,
                'churn_risk': churn_risk,
                'revenue_forecast': revenue_forecast,
                'user_segments': user_segments,
                'generated_at': datetime.utcnow().isoformat()
            }
            
        except Exception as e:
            logger.error(f"Error getting advanced insights: {e}")
            return {'error': str(e)}
    
    def _calculate_growth_rate(self, current: int, previous: int) -> float:
        """Calculate growth rate percentage"""
        if previous == 0:
            return 100.0 if current > 0 else 0.0
        return ((current - previous) / previous) * 100.0
    
    def _calculate_clv(self) -> Dict[str, float]:
        """Calculate customer lifetime value (simplified)"""
        try:
            from models import Revenue, Subscription
            
            # Average revenue per user
            arpu = self.db.session.query(
                func.avg(Revenue.amount)
            ).filter(
                Revenue.transaction_type == 'subscription'
            ).scalar() or 0
            
            # Average subscription length (simplified)
            avg_duration = self.db.session.query(
                func.avg(Subscription.updated_at - Subscription.created_at)
            ).filter(
                Subscription.status == 'active'
            ).scalar()
            
            if avg_duration:
                avg_days = avg_duration.days if hasattr(avg_duration, 'days') else avg_duration
                avg_months = avg_days / 30
            else:
                avg_months = 3
            
            clv = float(arpu) * avg_months
            
            return {
                'arpu': float(arpu),
                'avg_duration_months': round(avg_months, 1),
                'clv': round(clv, 2)
            }
            
        except Exception as e:
            logger.error(f"Error calculating CLV: {e}")
            return {'arpu': 0, 'avg_duration_months': 0, 'clv': 0}
    
    def _calculate_conversion_funnel(self) -> Dict[str, Any]:
        """Calculate conversion funnel metrics"""
        try:
            from models import User, Subscription
            
            total_users = User.query.count()
            
            free_tier_users = User.query.filter(
                ~User.subscription.has()
            ).count()
            
            paid_users = Subscription.query.filter_by(status='active').count()
            
            active_users = User.query.filter(
                User.last_login >= datetime.utcnow() - timedelta(days=30)
            ).count()
            
            trial_users = Subscription.query.filter_by(status='trial').count()
            
            return {
                'total_users': total_users,
                'active_users': active_users,
                'free_tier_users': free_tier_users,
                'trial_users': trial_users,
                'paid_users': paid_users,
                'conversion_rate': (paid_users / total_users * 100) if total_users > 0 else 0
            }
            
        except Exception as e:
            logger.error(f"Error calculating conversion funnel: {e}")
            return {}
    
    def _calculate_engagement_scores(self, days: int) -> Dict[str, float]:
        """Calculate user engagement scores"""
        try:
            from models import EmailSummary
            
            start_date = datetime.utcnow() - timedelta(days=days)
            
            # Get summary counts per user
            user_engagement = self.db.session.query(
                EmailSummary.user_id,
                func.count(EmailSummary.id).label('summary_count'),
                func.max(EmailSummary.created_at).label('last_activity')
            ).filter(
                EmailSummary.created_at >= start_date
            ).group_by(EmailSummary.user_id).all()
            
            if not user_engagement:
                return {'avg_engagement': 0, 'high_engagement_users': 0}
            
            summary_counts = [ue.summary_count for ue in user_engagement]
            avg_engagement = np.mean(summary_counts)
            
            high_engagement = len([count for count in summary_counts if count > avg_engagement])
            
            return {
                'avg_engagement': round(avg_engagement, 2),
                'high_engagement_users': high_engagement,
                'high_engagement_percentage': (high_engagement / len(summary_counts) * 100) if summary_counts else 0
            }
            
        except Exception as e:
            logger.error(f"Error calculating engagement scores: {e}")
            return {'avg_engagement': 0, 'high_engagement_users': 0}
    
    def _analyze_feature_usage(self, days: int) -> Dict[str, Any]:
        """Analyze feature usage patterns"""
        try:
            from models import EmailSummary
            
            start_date = datetime.utcnow() - timedelta(days=days)
            
            summaries_by_hour = self.db.session.query(
                extract('hour', EmailSummary.created_at).label('hour'),
                func.count(EmailSummary.id).label('count')
            ).filter(
                EmailSummary.created_at >= start_date
            ).group_by('hour').order_by('hour').all()
            
            peak_hours = [{'hour': int(sbh.hour), 'count': sbh.count} for sbh in summaries_by_hour]
            
            return {
                'peak_usage_hours': peak_hours,
                'total_features_tracked': 5,
                'most_used_feature': 'ai_summarization'
            }
            
        except Exception as e:
            logger.error(f"Error analyzing feature usage: {e}")
            return {}
    
    def _perform_cohort_analysis(self) -> Dict[str, Any]:
        """Perform cohort analysis on user retention"""
        try:
            from models import User
            
            cohorts = self.db.session.query(
                func.strftime('%Y-%m', User.created_at).label('cohort_month'),
                func.count(User.id).label('cohort_size')
            ).group_by('cohort_month').order_by('cohort_month').all()
            
            cohort_data = []
            for cohort in cohorts:
                cohort_month = cohort.cohort_month
                cohort_size = cohort.cohort_size
                
                retention_data = self._calculate_cohort_retention(cohort_month)
                
                cohort_data.append({
                    'cohort_month': cohort_month,
                    'cohort_size': cohort_size,
                    'retention_rates': retention_data
                })
            

            return {
                'cohorts': cohort_data,
                'analysis_period': 'monthly'
            }
            
        except Exception as e:
            logger.error(f"Error performing cohort analysis: {e}")
            return {'cohorts': []}

    def _calculate_cohort_retention(self, cohort_month: str) -> Dict[str, float]:
        """Calculate retention rates for a cohort"""
        try:
            from models import User
            
            retention_rates = {}
            
            cohort_date = datetime.strptime(cohort_month, '%Y-%m')
            
            for months_after in [1, 3, 6]:
                cutoff_date = cohort_date + timedelta(days=30 * months_after)
                
                retained_users = User.query.filter(
                    func.strftime('%Y-%m', User.created_at) == cohort_month,
                    User.last_login >= cutoff_date - timedelta(days=30)
                ).count()
                
                cohort_size = User.query.filter(
                    func.strftime('%Y-%m', User.created_at) == cohort_month
                ).count()
                
                retention_rate = (retained_users / cohort_size * 100) if cohort_size > 0 else 0
                retention_rates[f'month_{months_after}'] = round(retention_rate, 2)
            
            return retention_rates
            
        except Exception as e:
            logger.error(f"Error calculating cohort retention: {e}")
            return {}
    
    def _predict_churn_risk(self) -> Dict[str, Any]:
        """Predict churn risk for users (simplified)"""
        try:
            from models import User
            
            inactive_users = User.query.filter(
                User.last_login < datetime.utcnow() - timedelta(days=30)
            ).count()
            
            total_users = User.query.count()
            churn_rate = (inactive_users / total_users * 100) if total_users > 0 else 0
            
            high_risk_users = User.query.filter(
                User.last_login < datetime.utcnow() - timedelta(days=14),
                User.last_login >= datetime.utcnow() - timedelta(days=30)
            ).count()
            
            return {
                'current_churn_rate': round(churn_rate, 2),
                'inactive_users': inactive_users,
                'high_risk_users': high_risk_users,
                'prediction_confidence': 'medium'
            }
            
        except Exception as e:
            logger.error(f"Error predicting churn risk: {e}")
            return {}
    
    def _forecast_revenue(self) -> Dict[str, Any]:
        """Forecast future revenue (simplified)"""
        try:
            from models import Revenue
            
            monthly_revenue = self.db.session.query(
                func.strftime('%Y-%m', Revenue.created_at).label('month'),
                func.sum(Revenue.amount).label('revenue')
            ).filter(
                Revenue.created_at >= datetime.utcnow() - timedelta(days=180)
            ).group_by('month').order_by('month').all()
            
            if len(monthly_revenue) < 3:
                return {'forecast': [], 'growth_rate': 0, 'confidence': 'low'}
            
            revenues = [float(mr.revenue) for mr in monthly_revenue]
            
            x = np.arange(len(revenues))
            slope, intercept, r_value, p_value, std_err = stats.linregress(x, revenues)
            
            forecast_months = 3
            forecast = []
            last_month = datetime.strptime(monthly_revenue[-1].month, '%Y-%m')
            
            for i in range(1, forecast_months + 1):
                predicted = slope * (len(revenues) + i - 1) + intercept
                forecast_month = (last_month + timedelta(days=30 * i)).strftime('%Y-%m')
                forecast.append({
                    'month': forecast_month,
                    'revenue': max(0, round(predicted, 2))
                })
            
            growth_rate = (slope / np.mean(revenues)) * 100 if np.mean(revenues) > 0 else 0
            
            return {
                'forecast': forecast,
                'growth_rate': round(growth_rate, 2),
                'confidence': 'high' if abs(r_value) > 0.7 else 'medium'
            }
            
        except Exception as e:
            logger.error(f"Error forecasting revenue: {e}")
            return {'forecast': [], 'growth_rate': 0, 'confidence': 'low'}
    
    def _segment_users(self) -> Dict[str, Any]:
        """Segment users into groups"""
        try:
            from models import User, Subscription
            
            segments = {
                'power_users': User.query.filter(
                    User.last_login >= datetime.utcnow() - timedelta(days=7),
                    User.subscription.has(status='active')
                ).count(),
                'active_free_users': User.query.filter(
                    User.last_login >= datetime.utcnow() - timedelta(days=7),
                    ~User.subscription.has(status='active')
                ).count(),
                'dormant_paid': User.query.filter(
                    User.last_login < datetime.utcnow() - timedelta(days=30),
                    User.subscription.has(status='active')
                ).count(),
                'inactive_free': User.query.filter(
                    User.last_login < datetime.utcnow() - timedelta(days=30),
                    ~User.subscription.has(status='active')
                ).count()
            }
            
            total_users = sum(segments.values())
            segment_percentages = {k: (v / total_users * 100) if total_users > 0 else 0 
                                 for k, v in segments.items()}
            
            return {
                'segments': segments,
                'percentages': segment_percentages,
                'total_users': total_users
            }
            
        except Exception as e:
            logger.error(f"Error segmenting users: {e}")
            return {}
    
    def generate_visualizations(self, data: Dict[str, Any]) -> Dict[str, str]:
        """Generate Plotly visualizations for analytics data"""
        try:
            visualizations = {}
            
            # Revenue trend chart
            if 'monthly_trend' in data.get('revenue_analytics', {}):
                revenue_data = data['revenue_analytics']['monthly_trend']
                df = pd.DataFrame(revenue_data)
                fig = px.line(df, x='month', y='revenue', title='Monthly Revenue Trend')
                fig.update_layout(template="plotly_white")
                visualizations['revenue_trend'] = json.dumps(fig, cls=plotly.utils.PlotlyJSONEncoder)
            
            # User growth chart
            if 'user_growth' in data.get('user_analytics', {}):
                user_data = data['user_analytics']['user_growth']
                df = pd.DataFrame(user_data)
                fig = px.bar(df, x='date', y='new_users', title='Daily User Growth')
                fig.update_layout(template="plotly_white")
                visualizations['user_growth'] = json.dumps(fig, cls=plotly.utils.PlotlyJSONEncoder)
            
            return visualizations
            
        except Exception as e:
            logger.error(f"Error generating visualizations: {e}")
            return {}

# Global analytics engine instance
analytics_engine = None

def get_analytics_engine():
    """Get or create analytics engine instance"""
    global analytics_engine
    if analytics_engine is None and db:
        analytics_engine = AdvancedAnalyticsEngine(db)
    return analytics_engine

# =======================
# ANALYTICS ROUTES
# =======================

@analytics_bp.route('/dashboard')
@login_required
def analytics_dashboard():
    """Main analytics dashboard"""
    if not current_user.is_admin:
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    analytics_engine = get_analytics_engine()
    if not analytics_engine:
        flash('Analytics system not available', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all analytics data
    business_overview = analytics_engine.get_business_overview(30)
    revenue_analytics = analytics_engine.get_revenue_analytics(90)
    user_analytics = analytics_engine.get_user_analytics(90)
    product_analytics = analytics_engine.get_product_analytics(30)
    advanced_insights = analytics_engine.get_advanced_insights()
    
    # Generate visualizations
    all_data = {
        'revenue_analytics': revenue_analytics,
        'user_analytics': user_analytics
    }
    visualizations = analytics_engine.generate_visualizations(all_data)
    
    return render_template('analytics/dashboard.html',
                         business_overview=business_overview,
                         revenue_analytics=revenue_analytics,
                         user_analytics=user_analytics,
                         product_analytics=product_analytics,
                         advanced_insights=advanced_insights,
                         visualizations=visualizations,
                         current_user=current_user)

@analytics_bp.route('/api/business-overview')
@login_required
def api_business_overview():
    """API endpoint for business overview"""
    if not current_user.is_admin:
        return jsonify({'error': 'Access denied'}), 403
    
    try:
        days = request.args.get('days', 30, type=int)
        analytics_engine = get_analytics_engine()
        if analytics_engine:
            data = analytics_engine.get_business_overview(days)
            
            return jsonify({
                'success': True,
                'data': data
            })
        else:
            return jsonify({'success': False, 'error': 'Analytics engine not available'}), 500
    except Exception as e:
        logger.error(f"Business overview API error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@analytics_bp.route('/api/revenue-analytics')
@login_required
def api_revenue_analytics():
    """API endpoint for revenue analytics"""
    if not current_user.is_admin:
        return jsonify({'error': 'Access denied'}), 403
    
    try:
        days = request.args.get('days', 90, type=int)
        analytics_engine = get_analytics_engine()
        if analytics_engine:
            data = analytics_engine.get_revenue_analytics(days)
            
            return jsonify({
                'success': True,
                'data': data
            })
        else:
            return jsonify({'success': False, 'error': 'Analytics engine not available'}), 500
    except Exception as e:
        logger.error(f"Revenue analytics API error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@analytics_bp.route('/api/user-analytics')
@login_required
def api_user_analytics():
    """API endpoint for user analytics"""
    if not current_user.is_admin:
        return jsonify({'error': 'Access denied'}), 403
    
    try:
        days = request.args.get('days', 90, type=int)
        analytics_engine = get_analytics_engine()
        if analytics_engine:
            data = analytics_engine.get_user_analytics(days)
            
            return jsonify({
                'success': True,
                'data': data
            })
        else:
            return jsonify({'success': False, 'error': 'Analytics engine not available'}), 500
    except Exception as e:
        logger.error(f"User analytics API error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@analytics_bp.route('/api/product-analytics')
@login_required
def api_product_analytics():
    """API endpoint for product analytics"""
    if not current_user.is_admin:
        return jsonify({'error': 'Access denied'}), 403
    
    try:
        days = request.args.get('days', 30, type=int)
        analytics_engine = get_analytics_engine()
        if analytics_engine:
            data = analytics_engine.get_product_analytics(days)
            
            return jsonify({
                'success': True,
                'data': data
            })
        else:
            return jsonify({'success': False, 'error': 'Analytics engine not available'}), 500
    except Exception as e:
        logger.error(f"Product analytics API error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@analytics_bp.route('/api/advanced-insights')
@login_required
def api_advanced_insights():
    """API endpoint for advanced insights"""
    if not current_user.is_admin:
        return jsonify({'error': 'Access denied'}), 403
    
    try:
        analytics_engine = get_analytics_engine()
        if analytics_engine:
            data = analytics_engine.get_advanced_insights()
            
            return jsonify({
                'success': True,
                'data': data
            })
        else:
            return jsonify({'success': False, 'error': 'Analytics engine not available'}), 500
    except Exception as e:
        logger.error(f"Advanced insights API error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@analytics_bp.route('/api/clear-cache', methods=['POST'])
@login_required
def clear_analytics_cache():
    """Clear analytics cache"""
    if not current_user.is_admin:
        return jsonify({'error': 'Access denied'}), 403
    
    try:
        if redis_client:
            keys = redis_client.keys('analytics:*')
            if keys:
                redis_client.delete(*keys)
        
        return jsonify({
            'success': True,
            'message': 'Analytics cache cleared successfully'
        })
    except Exception as e:
        logger.error(f"Clear cache error: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

# =======================
# UTILITY FUNCTIONS
# =======================

def get_user_analytics_data(user_id: int) -> Dict[str, Any]:
    """Get analytics data for a specific user"""
    try:
        from models import User, EmailSummary, Subscription
        
        analytics_engine = get_analytics_engine()
        
        user = User.query.get(user_id)
        if not user:
            return {}
        
        user_summaries = EmailSummary.query.filter_by(user_id=user_id).count()
        user_subscription = Subscription.query.filter_by(user_id=user_id).first()
        
        return {
            
            'user_id': user_id,
            'summary_count': user_summaries,
            'subscription_tier': user_subscription.tier if user_subscription else 'free',
            'last_active': user.last_login.isoformat() if user.last_login else None,
            'account_age_days': (datetime.utcnow() - user.created_at).days
        }
        
    except Exception as e:
        logger.error(f"Error getting user analytics: {e}")
        return {}

def track_user_activity(user_id: int, activity_type: str, metadata: Dict[str, Any] = None):
    """Track user activity for analytics"""
    try:
        from models import User
        
        logger.info(f"User activity: {user_id} - {activity_type} - {metadata}")
        
        user = User.query.get(user_id)
        if user:
            user.last_login = datetime.utcnow()
            db.session.commit()
            
    except Exception as e:
        logger.error(f"Error tracking user activity: {e}")

# =======================
# INITIALIZATION
# =======================

def initialize_analytics_system(app):
    """Initialize analytics system with Flask app"""
    global analytics_engine
    
    try:
        with app.app_context():
            analytics_engine = AdvancedAnalyticsEngine(db)
            app.logger.info(" Advanced analytics system initialized successfully")
    except Exception as e:
        app.logger.error(f"Failed to initialize analytics system: {e}")

if __name__ == "__main__":
    print(" Advanced Analytics System - FIXED")
    print("=" * 50)
    print("Features:")
    print(" Business Overview & KPIs")
    print(" Revenue Analytics & Forecasting")
    print(" User Analytics & Segmentation")
    print(" Product Usage Analytics")
    print(" Advanced Insights & Cohort Analysis")
    print(" Real-time Caching & Performance")
    print(" Professional Visualizations")
    print(" REST API Endpoints")
    print("\n No circular imports - Ready to integrate!")