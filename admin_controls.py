#!/usr/bin/env python3
"""
Admin Controls System for Gmail AI Summarizer
Professional monetization and feature control panel
FIXED: No circular imports
"""

import os
import json
import logging
from datetime import datetime, timedelta
from flask import Blueprint, render_template, request, jsonify, flash, redirect, url_for
from flask_login import login_required, current_user
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func
import redis
from typing import Dict, Any, List

#  FIXED: Create db instance locally instead of importing from app
db = SQLAlchemy()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create blueprint - FIXED: Use consistent name
admin_bp = Blueprint('admin', __name__)

# Redis connection for real-time updates
try:
    redis_client = redis.Redis(
        host=os.getenv('REDIS_HOST', 'localhost'),
        port=int(os.getenv('REDIS_PORT', 6379)),
        db=0,
        decode_responses=True
    )
    redis_client.ping()
except Exception as e:
    logger.warning(f"Redis not available: {e}")
    redis_client = None

class AdminControlSystem:
    """
    Professional admin control system for monetization and feature management
    """
    
    def __init__(self, db_session):
        self.db = db_session
        self.settings = self.load_admin_settings()
        
    def load_admin_settings(self) -> Dict[str, Any]:
        """Load admin settings from database"""
        try:
            # Import models inside method to avoid circular imports
            from models import AdminSettings
            
            settings = AdminSettings.query.first()
            if not settings:
                # Create default settings
                settings = AdminSettings(
                    ads_enabled=False,
                    subscriptions_enabled=True,
                    premium_features_enabled=True,
                    free_tier_enabled=True,
                    knowledge_graph_enabled=True,
                    personalization_enabled=True,
                    insights_enabled=True,
                    stripe_test_mode=True,
                    default_plan='pro',
                    ad_revenue_rate=2.5,  # $2.5 per 1000 impressions
                    tax_rate=0.0,
                    currency='USD'
                )
                self.db.session.add(settings)
                self.db.session.commit()
            
            return {

                'ads_enabled': settings.ads_enabled,
                'subscriptions_enabled': settings.subscriptions_enabled,
                'premium_features_enabled': settings.premium_features_enabled,
                'free_tier_enabled': settings.free_tier_enabled,
                'knowledge_graph_enabled': settings.knowledge_graph_enabled,
                'personalization_enabled': settings.personalization_enabled,
                'insights_enabled': settings.insights_enabled,
                'stripe_test_mode': settings.stripe_test_mode,
                'default_plan': settings.default_plan,
                'ad_revenue_rate': settings.ad_revenue_rate,
                'tax_rate': settings.tax_rate,
                'currency': settings.currency

            }
        except Exception as e:

            logger.error(f"Error loading admin settings: {e}")
            return self.get_default_settings()
    
    def get_default_settings(self) -> Dict[str, Any]:
        """Get default admin settings"""
        return {

            'ads_enabled': False,
            'subscriptions_enabled': True,
            'premium_features_enabled': True,
            'free_tier_enabled': True,
            'knowledge_graph_enabled': True,
            'personalization_enabled': True,
            'insights_enabled': True,
            'stripe_test_mode': True,
            'default_plan': 'pro',
            'ad_revenue_rate': 2.5,
            'tax_rate': 0.0,
            'currency': 'USD'

        }
    
    def update_setting(self, setting_name: str, value: Any) -> bool:
        """Update a single admin setting"""
        try:
            from models import AdminSettings, FeatureFlag
            
            settings = AdminSettings.query.first()
            if not settings:
                settings = AdminSettings()
                self.db.session.add(settings)
            
            if hasattr(settings, setting_name):
                setattr(settings, setting_name, value)
                self.db.session.commit()
                
                # Update cache and feature flags
                self.settings[setting_name] = value
                self._update_feature_flags()
                
                # Notify via Redis if available
                if redis_client:
                    redis_client.publish('admin_settings_update', json.dumps({
                        'setting': setting_name,
                        'value': value,
                        'timestamp': datetime.utcnow().isoformat()
                    }))
                
                logger.info(f"Admin setting updated: {setting_name} = {value}")
                return True
            else:
                logger.error(f"Invalid setting name: {setting_name}")
                return False
                
        except Exception as e:
            logger.error(f"Error updating setting {setting_name}: {e}")
            self.db.session.rollback()
            return False
    
    def toggle_ads_system(self, enabled: bool) -> Dict[str, Any]:
        """Toggle advertising system on/off"""
        success = self.update_setting('ads_enabled', enabled)
        
        if success:
            # Initialize ad system if enabled
            if enabled:
                self._initialize_ad_system()
            
            return {
                'success': True,
                'message': f'Advertising system {"enabled" if enabled else "disabled"}',
                'ads_enabled': enabled
            }
        else:
            return {

                'success': False,
                'message': 'Failed to update advertising system'

            }
    
    def toggle_monetization(self, enabled: bool) -> Dict[str, Any]:
        """Toggle subscription monetization on/off"""
        success = self.update_setting('subscriptions_enabled', enabled)
        
        if success:
            return {

                'success': True,
                'message': f'Subscription monetization {"enabled" if enabled else "disabled"}',
                'subscriptions_enabled': enabled

            }
        else:
            return {

                'success': False,
                'message': 'Failed to update monetization system'
            }
    
    def _initialize_ad_system(self):
        """Initialize advertising system"""
        try:
            # This would integrate with ad networks
            logger.info("Initializing advertising system...")
            
            # Placeholder for ad network integration
            # Google AdSense, Media.net, etc.
            
        except Exception as e:
            logger.error(f"Error initializing ad system: {e}")
    
    def _update_feature_flags(self):
        """Update feature flags based on admin settings"""
        try:
            from models import FeatureFlag
            
            # Update feature flags in database
            feature_mappings = {

                'ads_enabled': 'ads',
                'subscriptions_enabled': 'subscriptions',
                'premium_features_enabled': 'premium_features',
                'free_tier_enabled': 'free_tier',
                'knowledge_graph_enabled': 'knowledge_graph',
                'personalization_enabled': 'personalization',
                'insights_enabled': 'insights'

            }
            
            for setting_name, feature_name in feature_mappings.items():
                feature_flag = FeatureFlag.query.filter_by(name=feature_name).first()
                if not feature_flag:
                    feature_flag = FeatureFlag(name=feature_name)
                    self.db.session.add(feature_flag)
                
                feature_flag.enabled = self.settings.get(setting_name, False)
                feature_flag.updated_at = datetime.utcnow()
            
            self.db.session.commit()
            logger.info("Feature flags updated successfully")
            
        except Exception as e:
            logger.error(f"Error updating feature flags: {e}")
            self.db.session.rollback()
    
    def get_revenue_analytics(self, days: int = 30) -> Dict[str, Any]:
        """Get revenue analytics for the specified period"""
        try:
            from models import User, Subscription
            
            start_date = datetime.utcnow() - timedelta(days=days)
            
            # User statistics
            total_users = User.query.count()
            active_subscriptions = Subscription.query.filter_by(status='active').count()
            conversion_rate = (active_subscriptions / total_users * 100) if total_users > 0 else 0
            
            # For Revenue model - handle case where Revenue might not exist
            try:
                from models import Revenue
                subscription_revenue = db.session.query(
                    func.sum(Revenue.amount).label('total'),
                    func.count(Revenue.id).label('transactions')
                ).filter(
                    Revenue.transaction_type == 'subscription',
                    Revenue.created_at >= start_date
                ).first()
                
                ad_revenue = db.session.query(
                    func.sum(Revenue.amount).label('total'),
                    func.count(Revenue.id).label('transactions')
                ).filter(
                    Revenue.transaction_type == 'advertisement', 
                    Revenue.created_at >= start_date
                ).first()
                
                sub_total = float(subscription_revenue[0] or 0) if subscription_revenue else 0
                sub_transactions = subscription_revenue[1] or 0 if subscription_revenue else 0
                ad_total = float(ad_revenue[0] or 0) if ad_revenue else 0
                ad_transactions = ad_revenue[1] or 0 if ad_revenue else 0
                
            except ImportError:
                # Fallback if Revenue model doesn't exist
                sub_total, sub_transactions, ad_total, ad_transactions = 0, 0, 0, 0
            
            return {
                'subscription_revenue': {
                    'total': sub_total,
                    'transactions': sub_transactions
                },
                'ad_revenue': {
                    'total': ad_total,
                    'transactions': ad_transactions
                },
                'user_metrics': {
                    'total_users': total_users,
                    'active_subscriptions': active_subscriptions,
                    'conversion_rate': round(conversion_rate, 2)
                },
                'period': f'last_{days}_days'
            }
            
        except Exception as e:
            logger.error(f"Error getting revenue analytics: {e}")
            return {
                'subscription_revenue': {'total': 0, 'transactions': 0},
                'ad_revenue': {'total': 0, 'transactions': 0},
                'user_metrics': {
                    'total_users': 0,
                    'active_subscriptions': 0,
                    'conversion_rate': 0
                },
                'period': f'last_{days}_days'
            }
    
    def get_system_health(self) -> Dict[str, Any]:
        """Get system health status"""
        try:
            # Database health
            db_health = db.session.execute("SELECT 1").fetchone() is not None
            
            # Cache health
            cache_health = False
            if redis_client:
                try:
                    redis_client.ping()
                    cache_health = True
                except:
                    cache_health = False
            
            # Feature health
            features_health = {

                'ai_summaries': True,
                'knowledge_graph': self.settings.get('knowledge_graph_enabled', True),
                'personalization': self.settings.get('personalization_enabled', True),
                'subscriptions': self.settings.get('subscriptions_enabled', True),
                'ads': self.settings.get('ads_enabled', False)
            }
            
            return {

                'database': db_health,
                'cache': cache_health,
                'features': features_health,
                'timestamp': datetime.utcnow().isoformat(),
                'overall_health': db_health

            }
            
        except Exception as e:
            logger.error(f"Error getting system health: {e}")
            return {

                'database': False,
                'cache': False,
                'features': {},
                'timestamp': datetime.utcnow().isoformat(),
                'overall_health': False

            }

# Global admin control system instance
admin_system = None

def get_admin_system():
    """Get or create admin control system instance"""
    global admin_system
    if admin_system is None and db:
        admin_system = AdminControlSystem(db)
    return admin_system

# =======================
# ADMIN ROUTES
# =======================

@admin_bp.route('/')
@login_required
def admin_controls():


    """Main admin controls dashboard"""

    if not current_user.is_admin:

        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    admin_system = get_admin_system()
    if admin_system:
        revenue_analytics = admin_system.get_revenue_analytics(30)
        system_health = admin_system.get_system_health()
        
        return render_template('admin/controls.html',
                             settings=admin_system.settings,
                             revenue=revenue_analytics,
                             system_health=system_health,
                             current_user=current_user)
    else:
        flash('Admin system not initialized', 'error')
        return redirect(url_for('dashboard'))

@admin_bp.route('/api/toggle-ads', methods=['POST'])
@login_required
def toggle_ads():

    """Toggle advertising system"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    try:
        data = request.get_json()
        enabled = data.get('enabled', False)
        
        admin_system = get_admin_system()
        if admin_system:
            result = admin_system.toggle_ads_system(enabled)
            return jsonify(result)
        else:
            return jsonify({'success': False, 'message': 'Admin system not available'}), 500
    except Exception as e:
        logger.error(f"Toggle ads error: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@admin_bp.route('/api/toggle-monetization', methods=['POST'])
@login_required

def toggle_monetization():
    """Toggle subscription monetization"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    try:
        data = request.get_json()
        enabled = data.get('enabled', False)
        
        admin_system = get_admin_system()
        if admin_system:
            result = admin_system.toggle_monetization(enabled)
            return jsonify(result)
        else:
            return jsonify({'success': False, 'message': 'Admin system not available'}), 500
    except Exception as e:
        logger.error(f"Toggle monetization error: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@admin_bp.route('/api/update-setting', methods=['POST'])
@login_required
def update_setting():
    """Update individual admin setting"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    
    try:
        data = request.get_json()
        setting_name = data.get('setting_name')
        value = data.get('value')

        
        if not setting_name or value is None:
            return jsonify({'success': False, 'message': 'Invalid parameters'}), 400

        
        admin_system = get_admin_system()
        if admin_system:
            success = admin_system.update_setting(setting_name, value)

            
            if success:
                return jsonify({
                    'success': True,
                    'message': f'Setting {setting_name} updated successfully'
                })
            else:
                return jsonify({
                    'success': False,
                    'message': f'Failed to update {setting_name}'
                })
        else:
            return jsonify({'success': False, 'message': 'Admin system not available'}), 500
            
    except Exception as e:
        logger.error(f"Update setting error: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@admin_bp.route('/api/revenue-analytics')
@login_required
def get_revenue_analytics():
    """Get revenue analytics data"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    try:
        days = request.args.get('days', 30, type=int)
        admin_system = get_admin_system()
        if admin_system:
            analytics = admin_system.get_revenue_analytics(days)
            
            return jsonify({
                'success': True,
                'data': analytics
            })
        else:
            return jsonify({'success': False, 'message': 'Admin system not available'}), 500
    except Exception as e:
        logger.error(f"Revenue analytics error: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

@admin_bp.route('/api/system-health')
@login_required
def get_system_health():
    """Get system health status"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    try:
        admin_system = get_admin_system()
        if admin_system:
            health = admin_system.get_system_health()
            
            return jsonify({
                'success': True,
                'data': health
            })
        else:
            return jsonify({'success': False, 'message': 'Admin system not available'}), 500
    except Exception as e:
        logger.error(f"System health error: {e}")
        return jsonify({'success': False, 'message': 'Internal server error'}), 500

# =======================
# INITIALIZATION
# =======================

def initialize_admin_controls(app):
    """Initialize admin controls with Flask app"""
    global admin_system
    
    try:
        # Initialize db with app
        db.init_app(app)
        
        with app.app_context():
            admin_system = AdminControlSystem(db)
            app.logger.info(" Admin controls system initialized successfully")
    except Exception as e:
        app.logger.error(f"Failed to initialize admin controls: {e}")

print(" ADMIN_CONTROLS.PY FIXED - No circular imports")
print(" Ready for integration with app.py")
