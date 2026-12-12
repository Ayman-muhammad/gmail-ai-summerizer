import os
import logging
import stripe
from datetime import datetime, timedelta
from flask import Blueprint, request, jsonify, session, redirect, url_for, current_app
from flask_login import login_required, current_user
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func, and_, or_

#  FIXED: Create db instance locally instead of importing from models
db = SQLAlchemy()

# Initialize Blueprint
monetization_bp = Blueprint('monetization', __name__)

# Initialize Stripe - FIXED: Safe initialization
try:
    stripe.api_key = os.getenv('STRIPE_SECRET_KEY', '')
    if not stripe.api_key:
        logging.warning("Stripe secret key not configured")
except Exception as e:
    logging.warning(f"Stripe initialization failed: {e}")
    stripe = None

# ======================= #
# MONETIZATION CORE ENGINE
# ======================= #

class MonetizationEngine:
    """Core monetization engine handling subscriptions, payments, and revenue optimization"""
    
    def __init__(self):
        self.stripe = stripe
        self.logger = logging.getLogger(__name__)
    
    def create_checkout_session(self, user_id, plan_tier, success_url=None, cancel_url=None):
        """Create Stripe checkout session for subscription"""
        # Import config inside method to avoid circular imports
        from config import is_feature_enabled
        
        if not is_feature_enabled('subscriptions'):
            raise Exception('Subscription system is disabled')
        
        # Import models inside method
        from models import User, Subscription
        
        user = User.query.get(user_id)
        if not user:
            raise Exception('User not found')
        
        try:
            # Get or create Stripe customer
            customer_id = self.get_or_create_customer(user)
            
            # Create checkout session
            checkout_session = self.stripe.checkout.Session.create(
                customer=customer_id,
                payment_method_types=['card'],
                line_items=[{
                    'price': self.get_stripe_price_id(plan_tier),
                    'quantity': 1,
                }],
                mode='subscription',
                success_url=success_url or url_for('monetization.subscription_success', _external=True),
                cancel_url=cancel_url or url_for('pricing', _external=True),
                metadata={
                    'user_id': str(user.id),
                    'plan_tier': plan_tier
                },
                subscription_data={
                    'metadata': {
                        'user_id': str(user.id),
                        'plan_tier': plan_tier
                    }
                }
            )
            
            self.logger.info(f"Created checkout session for user {user.email}, plan: {plan_tier}")
            return checkout_session
            
        except Exception as e:
            self.logger.error(f"Failed to create checkout session: {e}")
            raise
    
    def get_or_create_customer(self, user):
        """Get existing Stripe customer or create new one"""
        from models import Subscription
        
        if user.subscription and user.subscription.stripe_customer_id:
            return user.subscription.stripe_customer_id
        
        try:
            # Create new Stripe customer
            customer = self.stripe.Customer.create(
                email=user.email,
                name=user.name,
                metadata={'user_id': str(user.id)}
            )
            
            # Update user subscription with customer ID
            if not user.subscription:
                subscription = Subscription(
                    user_id=user.id,
                    tier='free',
                    status='active'
                )
                db.session.add(subscription)
            
            user.subscription.stripe_customer_id = customer.id
            db.session.commit()
            
            return customer.id
            
        except Exception as e:
            self.logger.error(f"Failed to create Stripe customer: {e}")
            raise
    
    def get_stripe_price_id(self, plan_tier):
        """Get Stripe price ID for plan tier"""
        # Use environment variables for price IDs
        price_map = {
            'pro': os.getenv('STRIPE_PRO_PRICE_ID', 'price_pro_monthly'),
            'premium': os.getenv('STRIPE_PREMIUM_PRICE_ID', 'price_premium_monthly'),
            'enterprise': os.getenv('STRIPE_ENTERPRISE_PRICE_ID', 'price_enterprise_monthly')
        }
        
        if plan_tier not in price_map:
            raise Exception(f"Invalid plan tier: {plan_tier}")
        
        return price_map[plan_tier]
    
    def handle_webhook(self, payload, sig_header):
        """Handle Stripe webhook events"""
        from config import is_feature_enabled
        
        if not is_feature_enabled('subscriptions'):
            return jsonify({'error': 'Subscriptions disabled'}), 403
        
        try:
            webhook_secret = os.getenv('STRIPE_WEBHOOK_SECRET')
            if not webhook_secret:
                self.logger.error("Stripe webhook secret not configured")
                return jsonify({'error': 'Webhook not configured'}), 500
                
            event = self.stripe.Webhook.construct_event(
                payload, sig_header, webhook_secret
            )
        except ValueError as e:
            self.logger.error(f"Invalid Stripe webhook payload: {e}")
            return jsonify({'error': 'Invalid payload'}), 400
        except self.stripe.error.SignatureVerificationError as e:
            self.logger.error(f"Invalid Stripe webhook signature: {e}")
            return jsonify({'error': 'Invalid signature'}), 400
        
        # Handle different event types
        event_handlers = {
            'customer.subscription.created': self._handle_subscription_created,
            'customer.subscription.updated': self._handle_subscription_updated,
            'customer.subscription.deleted': self._handle_subscription_deleted,
            'invoice.payment_succeeded': self._handle_payment_succeeded,
            'invoice.payment_failed': self._handle_payment_failed,
        }
        
        handler = event_handlers.get(event['type'])
        if handler:
            handler(event['data']['object'])
        
        return jsonify({'status': 'success'})
    
    def _handle_subscription_created(self, subscription):
        """Handle new subscription creation"""
        from models import User, Subscription
        
        user_id = subscription['metadata'].get('user_id')
        plan_tier = subscription['metadata'].get('plan_tier')
        
        if not user_id or not plan_tier:
            self.logger.error("Missing metadata in subscription")
            return
            
        user = User.query.get(user_id)
        if not user:
            self.logger.error(f"User not found for subscription: {user_id}")
            return
        
        # Update user subscription
        if not user.subscription:
            user_subscription = Subscription(user_id=user.id)
            db.session.add(user_subscription)
        else:
            user_subscription = user.subscription
        
        user_subscription.tier = plan_tier
        user_subscription.status = 'active'
        user_subscription.stripe_subscription_id = subscription['id']
        
        # Safe access to subscription items
        if subscription.get('items') and subscription['items'].get('data'):
            user_subscription.stripe_price_id = subscription['items']['data'][0]['price']['id']
        
        if subscription.get('current_period_start'):
            user_subscription.current_period_start = datetime.fromtimestamp(subscription['current_period_start'])
        
        if subscription.get('current_period_end'):
            user_subscription.current_period_end = datetime.fromtimestamp(subscription['current_period_end'])
        
        db.session.commit()
        self.logger.info(f"Subscription created for user {user.email}, tier: {plan_tier}")
    
    def _handle_subscription_updated(self, subscription):
        """Handle subscription updates"""
        from models import Subscription
        
        user_subscription = Subscription.query.filter_by(
            stripe_subscription_id=subscription['id']
        ).first()
        
        if user_subscription:
            user_subscription.status = subscription.get('status', 'active')
                
            if subscription.get('current_period_start'):
                user_subscription.current_period_start = datetime.fromtimestamp(subscription['current_period_start'])
            
            if subscription.get('current_period_end'):
                user_subscription.current_period_end = datetime.fromtimestamp(subscription['current_period_end'])
            
            user_subscription.cancel_at_period_end = subscription.get('cancel_at_period_end', False)
            
            db.session.commit()
            self.logger.info(f"Subscription updated for user {user_subscription.user.email}")
    
    def _handle_subscription_deleted(self, subscription):
        """Handle subscription cancellation"""
        from models import Subscription
        
        user_subscription = Subscription.query.filter_by(
            stripe_subscription_id=subscription['id']
        ).first()
        
        if user_subscription:
            # Downgrade to free plan but keep history
            user_subscription.tier = 'free'
            user_subscription.status = 'canceled'
            user_subscription.stripe_subscription_id = None
            
            db.session.commit()
            self.logger.info(f"Subscription canceled for user {user_subscription.user.email}")
    
    def _handle_payment_succeeded(self, invoice):
        """Handle successful payment"""
        from models import Subscription, PaymentHistory
        
        subscription_id = invoice.get('subscription')
        if not subscription_id:
            return
            
        user_subscription = Subscription.query.filter_by(
            stripe_subscription_id=subscription_id
        ).first()
        
        if user_subscription:
            # Record payment history
            payment = PaymentHistory(
                user_id=user_subscription.user_id,
                subscription_id=user_subscription.id,
                amount=invoice.get('amount_paid', 0),
                currency=invoice.get('currency', 'usd'),
                status='succeeded'
            )
            
            # Safe access to invoice fields
            if invoice.get('id'):
                payment.stripe_invoice_id = invoice['id']
            
            if invoice.get('payment_intent'):
                payment.stripe_payment_intent_id = invoice['payment_intent']
                
            status_transitions = invoice.get('status_transitions', {})
            if status_transitions.get('paid_at'):
                payment.paid_at = datetime.fromtimestamp(status_transitions['paid_at'])
            
            db.session.add(payment)
            db.session.commit()
            
            self.logger.info(f"Payment recorded for user {user_subscription.user.email}")
    
    def _handle_payment_failed(self, invoice):
        """Handle failed payment"""
        from models import Subscription, PaymentHistory
        
        subscription_id = invoice.get('subscription')
        if not subscription_id:
            return
            
        user_subscription = Subscription.query.filter_by(
            stripe_subscription_id=subscription_id
        ).first()
        
        if user_subscription:
            # Record failed payment
            payment = PaymentHistory(
                user_id=user_subscription.user_id,
                subscription_id=user_subscription.id,
                amount=invoice.get('amount_due', 0),
                currency=invoice.get('currency', 'usd'),
                status='failed',
                description=invoice.get('last_payment_error', {}).get('message', 'Payment failed')
            )
            
            if invoice.get('id'):
                payment.stripe_invoice_id = invoice['id']
                
            db.session.add(payment)
            db.session.commit()
            
            self.logger.warning(f"Payment failed for user {user_subscription.user.email}")

# ======================= #
# USAGE & BILLING MANAGEMENT
# ======================= #

class UsageManager:
    """Manage user usage tracking and billing limits"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
    
    def check_usage_limits(self, user_id, feature_name):
        """Check if user can use a specific feature"""
        from models import User
        
        user = User.query.get(user_id)
        if not user:
            return False, "User not found"
        
        if not user.subscription or user.subscription.status != 'active':
            return False, "No active subscription"
        
        # Use safe feature checking
        can_use, message = self._can_use_feature(user, feature_name)
        if not can_use:
            return False, message
        
        return True, "Usage allowed"
    
    def _can_use_feature(self, user, feature_name):
        """Check if user can use specific feature"""
        # Simplified feature access control
        tier = user.subscription.tier
        
        if tier == 'free':
            if feature_name in ['advanced_ai', 'api_access']:
                return False, "Upgrade to use this feature"
        
        return True, "Feature available"
    
    def track_usage(self, user_id, feature_name, amount=1):
        """Track feature usage for billing"""
        from models import User
        
        user = User.query.get(user_id)
        if not user:
            return False
        
        try:
            # Initialize usage stats if not exists
            if not user.usage_stats:
                user.usage_stats = {}
            
            # Track usage
            usage_key = f'{feature_name}_used'
            user.usage_stats[usage_key] = user.usage_stats.get(usage_key, 0) + amount
            
            db.session.commit()
            
            # Check if usage is approaching limits
            self._check_usage_alerts(user, feature_name)
            
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to track usage for user {user_id}: {e}")
            db.session.rollback()
            return False
    
    def _check_usage_alerts(self, user, feature_name):
        """Check if usage is approaching limits and send alerts"""
        limits = {
            'free': {'summarize': 50},
            'pro': {'summarize': 1000},
            'premium': {'summarize': 10000}
        }
        
        tier = user.subscription.tier
        feature_limit = limits.get(tier, {}).get(feature_name, 0)
        
        if feature_limit > 0:
            usage = user.usage_stats.get(f'{feature_name}_used', 0)
            usage_percent = (usage / feature_limit) * 100
            
            # Send alerts at 80% and 95% usage
            if usage_percent >= 95:
                self._send_usage_alert(user, feature_name, "critical", usage_percent)
            elif usage_percent >= 80:
                self._send_usage_alert(user, feature_name, "warning", usage_percent)
    
    def _send_usage_alert(self, user, feature_name, level, percent):
        """Send usage alert to user"""
        # In production, this would send email or in-app notifications
        self.logger.info(f"Usage alert for {user.email}: {feature_name} at {percent:.1f}% ({level})")
    
    def get_usage_summary(self, user_id):
        """Get comprehensive usage summary for user"""
        from models import User
        
        user = User.query.get(user_id)
        if not user:
            return None
        
        limits = {
            'free': {'summarize': 50, 'advanced_ai': 0, 'api_access': 0},
            'pro': {'summarize': 1000, 'advanced_ai': 100, 'api_access': 1000},
            'premium': {'summarize': 10000, 'advanced_ai': 5000, 'api_access': 10000},
            'enterprise': {'summarize': -1, 'advanced_ai': -1, 'api_access': -1}
        }
        
        tier = user.subscription.tier if user.subscription else 'free'
        tier_limits = limits.get(tier, {})
        
        usage_summary = {
            'tier': tier,
            'limits': tier_limits,
            'usage': {},
            'percentages': {}
        }
        
        for feature in ['summarize', 'advanced_ai', 'api_access']:
            used = user.usage_stats.get(f'{feature}_used', 0) if user.usage_stats else 0
            limit = tier_limits.get(feature, 0)
            
            usage_summary['usage'][feature] = {
                'used': used,
                'limit': limit,
                'remaining': limit - used if limit > 0 else float('inf')
            }
            
            if limit > 0:
                usage_summary['percentages'][feature] = min((used / limit) * 100, 100)
            else:
                usage_summary['percentages'][feature] = 0
        
        return usage_summary

# ======================= #
# REVENUE ANALYTICS
# ======================= #

class RevenueAnalytics:
    """Advanced revenue analytics and reporting"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
    
    def get_revenue_metrics(self, period_days=30):
        """Get comprehensive revenue metrics"""
        from models import Subscription, PaymentHistory, User
        
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=period_days)
        
        # MRR (Monthly Recurring Revenue)
        mrr = self._calculate_mrr()
        
        # ARR (Annual Recurring Revenue)
        arr = mrr * 12
        
        # Revenue by plan
        revenue_by_plan = self._get_revenue_by_plan(start_date, end_date)
        
        # New vs existing revenue
        new_revenue = self._get_new_revenue(start_date, end_date)
        existing_revenue = self._get_existing_revenue(start_date, end_date)
        
        # Churn rate
        churn_rate = self._calculate_churn_rate(start_date, end_date)
        
        # Customer metrics
        customer_metrics = self._get_customer_metrics(start_date, end_date)
        
        return {
            'mrr': mrr,
            'arr': arr,
            'revenue_by_plan': revenue_by_plan,
            'new_revenue': new_revenue,
            'existing_revenue': existing_revenue,
            'churn_rate': churn_rate,
            'customer_metrics': customer_metrics,
            'period': {
                'start_date': start_date.isoformat(),
                'end_date': end_date.isoformat(),
                'days': period_days
            }
        }
    
    def _calculate_mrr(self):
        """Calculate Monthly Recurring Revenue"""
        from models import Subscription
        
        active_subscriptions = Subscription.query.filter_by(
            status='active'
        ).all()
        
        mrr = 0
        for sub in active_subscriptions:
            if sub.tier == 'pro':
                mrr += 9.99
            elif sub.tier == 'premium':
                mrr += 24.99
            elif sub.tier == 'enterprise':
                mrr += 99.99  # Example enterprise price
        
        return mrr
    
    def _get_revenue_by_plan(self, start_date, end_date):
        """Get revenue breakdown by plan tier"""
        from models import PaymentHistory
        
        payments = PaymentHistory.query.filter(
            PaymentHistory.created_at.between(start_date, end_date),
            PaymentHistory.status == 'succeeded'
        ).all()
        
        revenue = {
            'free': 0,
            'pro': 0,
            'premium': 0,
            'enterprise': 0,
            'total': 0
        }
        
        for payment in payments:
            if payment.subscription:
                tier = payment.subscription.tier
                amount_usd = payment.amount / 100  # Convert from cents
                revenue[tier] += amount_usd
                revenue['total'] += amount_usd
        
        return revenue
    
    def _get_new_revenue(self, start_date, end_date):
        """Get revenue from new customers"""
        # This would require tracking customer acquisition dates
        # Simplified implementation for demo
        return 0
    
    def _get_existing_revenue(self, start_date, end_date):
        """Get revenue from existing customers"""
        # Simplified implementation
        revenue_data = self._get_revenue_by_plan(start_date, end_date)
        return revenue_data['total']
    
    def _calculate_churn_rate(self, start_date, end_date):
        """Calculate customer churn rate"""
        from models import Subscription
        
        # Simplified churn calculation
        start_count = Subscription.query.filter_by(
            status='active'
        ).filter(
            Subscription.created_at <= start_date
        ).count()
        
        churned_count = Subscription.query.filter(
            Subscription.status == 'canceled',
            Subscription.updated_at.between(start_date, end_date)
        ).count()
        
        if start_count > 0:
            return (churned_count / start_count) * 100
        return 0
    
    def _get_customer_metrics(self, start_date, end_date):
        """Get customer-related metrics"""
        from models import User, Subscription
        
        total_users = User.query.count()
        active_users = User.query.filter_by(is_active=True).count()
        new_users = User.query.filter(
            User.created_at.between(start_date, end_date)
        ).count()
        
        subscription_counts = {
            'free': Subscription.query.filter_by(tier='free').count(),
            'pro': Subscription.query.filter_by(tier='pro').count(),
            'premium': Subscription.query.filter_by(tier='premium').count(),
            'enterprise': Subscription.query.filter_by(tier='enterprise').count(),
        }
        
        return {
            'total_users': total_users,
            'active_users': active_users,
            'new_users': new_users,
            'subscription_counts': subscription_counts
        }

# ======================= #
# ADMIN MONETIZATION CONTROLS
# ======================= #

class AdminMonetizationManager:
    """Admin controls for monetization settings"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
    
    def get_monetization_settings(self):
        """Get current monetization settings"""
        from models import AdminSettings
        
        settings = AdminSettings.query.first()
        if not settings:
            settings = AdminSettings()
            db.session.add(settings)
            db.session.commit()
        
        return {
            'ads_enabled': getattr(settings, 'ads_enabled', False),
            'subscriptions_enabled': getattr(settings, 'subscriptions_enabled', True),
            'pricing_config': getattr(settings, 'pricing_config', {})
        }
    
    def update_monetization_settings(self, new_settings):
        """Update monetization settings"""
        from models import AdminSettings
        
        settings = AdminSettings.query.first()
        if not settings:
            settings = AdminSettings()
            db.session.add(settings)
        
        # Update settings with safe attribute access
        if 'ads_enabled' in new_settings:
            settings.ads_enabled = new_settings['ads_enabled']
        
        if 'subscriptions_enabled' in new_settings:
            settings.subscriptions_enabled = new_settings['subscriptions_enabled']
        
        if 'pricing_config' in new_settings:
            current_config = getattr(settings, 'pricing_config', {})
            settings.pricing_config = {
                **current_config,
                **new_settings['pricing_config']
            }
        
        settings.updated_at = datetime.utcnow()
        db.session.commit()
        
        self.logger.info("Monetization settings updated")
        return True
    
    def test_payment_system(self):
        """Test payment system connectivity"""
        try:
            # Test Stripe connectivity
            if stripe and hasattr(stripe, 'Balance'):
                stripe.Balance.retrieve()
                return True, "Payment system is working correctly"
            else:
                return False, "Stripe not configured properly"
                
        except Exception as e:
            self.logger.error(f"Payment system test failed: {e}")
            return False, f"Payment system test failed: {str(e)}"

# ======================= #
# FLASK ROUTES
# =======================

# Initialize managers
monetization_engine = MonetizationEngine()
usage_manager = UsageManager()
revenue_analytics = RevenueAnalytics()
admin_monetization_manager = AdminMonetizationManager()

# ======================= #
# USAGE LIMIT FUNCTIONS (for app.py integration)
# =======================

def check_usage_limits(user_id, feature_name):
    """Check if user can use a feature - for app.py integration"""
    return usage_manager.check_usage_limits(user_id, feature_name)

def track_usage(user_id, feature_name):
    """Track feature usage - for app.py integration"""
    return usage_manager.track_usage(user_id, feature_name, 1)

@monetization_bp.route('/create-checkout-session', methods=['POST'])
@login_required
def create_checkout_session():
    """Create Stripe checkout session for subscription"""
    from config import is_feature_enabled
    
    if not is_feature_enabled('subscriptions'):
        return jsonify({'error': 'Subscription system is disabled'}), 403
    
    try:
        data = request.get_json()
        plan_tier = data.get('plan_tier', 'pro')
        
        if plan_tier not in ['pro', 'premium', 'enterprise']:
            return jsonify({'error': f'Invalid plan tier: {plan_tier}'}), 400
        
        checkout_session = monetization_engine.create_checkout_session(
            user_id=current_user.id,
            plan_tier=plan_tier
        )
        
        return jsonify({
            'sessionId': checkout_session.id,
            'checkoutUrl': checkout_session.url
        })
        
    except Exception as e:
        logging.error(f"Failed to create checkout session: {e}")
        return jsonify({'error': str(e)}), 500

@monetization_bp.route('/webhook', methods=['POST'])
def stripe_webhook():
    """Handle Stripe webhook events"""
    if not stripe:
        return jsonify({'error': 'Stripe not configured'}), 500
        
    payload = request.get_data()
    sig_header = request.headers.get('Stripe-Signature')
    
    try:
        monetization_engine.handle_webhook(payload, sig_header)
        return jsonify({'status': 'success'})
    except Exception as e:
        logging.error(f"Webhook handling failed: {e}")
        return jsonify({'error': str(e)}), 500

@monetization_bp.route('/subscription/success')
@login_required
def subscription_success():
    """Handle successful subscription redirect"""
    subscription_data = None
    if current_user.subscription:
        subscription_data = {
            'tier': current_user.subscription.tier,
            'status': current_user.subscription.status
        }
    
    return jsonify({
        'message': 'Subscription successful!',
        'user': {
            'id': current_user.id,
            'email': current_user.email,
            'subscription': subscription_data
        }
    })

@monetization_bp.route('/subscription/cancel', methods=['POST'])
@login_required
def cancel_subscription():
    """Cancel user subscription"""
    if not current_user.subscription or not current_user.subscription.stripe_subscription_id:
        return jsonify({'error': 'No active subscription found'}), 400
    
    try:
        # Cancel at period end
        stripe.Subscription.modify(
            current_user.subscription.stripe_subscription_id,
            cancel_at_period_end=True
        )
        
        current_user.subscription.cancel_at_period_end = True
        db.session.commit()
        
        return jsonify({'message': 'Subscription will be canceled at the end of the billing period'})
        
    except Exception as e:
        logging.error(f"Failed to cancel subscription: {e}")
        return jsonify({'error': str(e)}), 500

@monetization_bp.route('/subscription/portal')
@login_required
def create_portal_session():
    """Create Stripe customer portal session"""
    if not current_user.subscription or not current_user.subscription.stripe_customer_id:
        return jsonify({'error': 'No subscription found'}), 400
    
    try:
        session = stripe.billing_portal.Session.create(
            customer=current_user.subscription.stripe_customer_id,
            return_url=url_for('dashboard', _external=True)
        )
        
        return jsonify({'url': session.url})
        
    except Exception as e:
        logging.error(f"Failed to create portal session: {e}")
        return jsonify({'error': str(e)}), 500

@monetization_bp.route('/usage/check', methods=['POST'])
@login_required
def check_usage():
    """Check if user can use a feature"""
    data = request.get_json()
    feature_name = data.get('feature_name')
    
    if not feature_name:
        return jsonify({'error': 'Feature name required'}), 400
    
    can_use, message = usage_manager.check_usage_limits(current_user.id, feature_name)
    
    return jsonify({
        'can_use': can_use,
        'message': message,
        'feature': feature_name
    })

@monetization_bp.route('/usage/track', methods=['POST'])
@login_required
def track_usage_route():
    """Track feature usage"""
    data = request.get_json()
    feature_name = data.get('feature_name')
    amount = data.get('amount', 1)
    
    if not feature_name:
        return jsonify({'error': 'Feature name required'}), 400
    
    success = usage_manager.track_usage(current_user.id, feature_name, amount)
    
    if success:
        return jsonify({'message': 'Usage tracked successfully'})
    else:
        return jsonify({'error': 'Failed to track usage'}), 500

@monetization_bp.route('/usage/summary')
@login_required
def get_usage_summary():
    """Get user usage summary"""
    summary = usage_manager.get_usage_summary(current_user.id)
    
    if summary:
        return jsonify(summary)
    else:
        return jsonify({'error': 'User not found'}), 404

# ======================= #
# ADMIN ROUTES
# ======================= #

@monetization_bp.route('/admin/monetization/settings', methods=['GET'])
@login_required
def get_monetization_settings_admin():
    """Get monetization settings (admin only)"""
    if not current_user.is_admin:
        return jsonify({'error': 'Admin access required'}), 403
    
    settings = admin_monetization_manager.get_monetization_settings()
    return jsonify(settings)

@monetization_bp.route('/admin/monetization/settings', methods=['PUT'])
@login_required
def update_monetization_settings_admin():
    """Update monetization settings (admin only)"""
    if not current_user.is_admin:
        return jsonify({'error': 'Admin access required'}), 403
    
    try:
        data = request.get_json()
        success = admin_monetization_manager.update_monetization_settings(data)
        
        if success:
            return jsonify({'message': 'Settings updated successfully'})
        else:
            return jsonify({'error': 'Failed to update settings'}), 500
            
    except Exception as e:
        logging.error(f"Failed to update monetization settings: {e}")
        return jsonify({'error': str(e)}), 500

@monetization_bp.route('/admin/analytics/revenue')
@login_required
def get_revenue_analytics_route():
    """Get revenue analytics (admin only)"""
    if not current_user.is_admin:
        return jsonify({'error': 'Admin access required'}), 403
    
    period_days = request.args.get('period_days', 30, type=int)
    metrics = revenue_analytics.get_revenue_metrics(period_days)
    
    return jsonify(metrics)

@monetization_bp.route('/admin/payments/test', methods=['POST'])
@login_required
def test_payment_system_admin():
    """Test payment system (admin only)"""
    if not current_user.is_admin:
        return jsonify({'error': 'Admin access required'}), 403
    
    success, message = admin_monetization_manager.test_payment_system()
    
    if success:
        return jsonify({'message': message})
    else:
        return jsonify({'error': message}), 500

# ======================= #
# INITIALIZATION
# =======================

def initialize_monetization(app):
    """Initialize monetization system with Flask app"""
    # Initialize db with app
    db.init_app(app)
    
    # Create default admin settings if they don't exist
    with app.app_context():
        from models import AdminSettings
        settings = AdminSettings.query.first()
        if not settings:
            settings = AdminSettings()
            db.session.add(settings)
            db.session.commit()
    
    app.logger.info(" Monetization system initialized successfully!")

print(" MONETIZATION.PY FIXED - No circular imports")
print(" Ready for integration with app.py")