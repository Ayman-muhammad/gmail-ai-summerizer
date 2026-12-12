#!/usr/bin/env python3
"""
Pricing Tiers System for Gmail AI Summarizer
Professional subscription plans and pricing management
FIXED: No circular imports
"""

import os
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from enum import Enum
from flask import Blueprint, render_template, request, jsonify, flash, redirect, url_for
from flask_login import login_required, current_user
from sqlalchemy import text
import stripe

#  FIXED: Safe imports without circular dependencies
try:
    from flask_sqlalchemy import SQLAlchemy
    
    # Create db instance locally
    # This will be initialized in the main app context
    @dataclass
    class DB:
        """Database instance placeholder"""
    db = SQLAlchemy()
    
    # Import models safely with error handling
    try:
        from models import User, Subscription, PricingTier as PricingTierModel, Feature as FeatureModel
    except ImportError as e:
        print(f"Models import warning: {e}")
        User = None
        Subscription = None
        PricingTierModel = None
        FeatureModel = None
        
except ImportError as e:
    print(f"SQLAlchemy import warning: {e}")
    db = None
    User = None
    Subscription = None
    PricingTierModel = None
    FeatureModel = None

#  FIXED: Import config safely
try:
    from config import current_config, is_feature_enabled
except ImportError:
    # Fallback config
    class FallbackConfig:
        DEBUG = True
        APP_NAME = "AI Summarizer"
    
    current_config = FallbackConfig()
    def is_feature_enabled(feature):
        return True

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create blueprint -  FIXED: Use correct variable name
pricing_bp = Blueprint('pricing', __name__, url_prefix='/pricing')

#=========================
# ENUMS AND DATA CLASSES
class BillingPeriod(Enum):
    """Billing period options"""
    MONTHLY = "monthly"
    YEARLY = "yearly"
    LIFETIME = "lifetime"

@dataclass
class PlanFeature:
    """Plan feature definition"""
    name: str
    description: str
    enabled: bool
    tooltip: str = ""
    highlight: bool = False

@dataclass
class PricingTierData:
    """Pricing tier definition"""
    id: str
    name: str
    description: str
    monthly_price: float
    yearly_price: float
    currency: str
    stripe_monthly_price_id: Optional[str] = None
    stripe_yearly_price_id: Optional[str] = None
    features: List[PlanFeature] = None
    popular: bool = False
    recommended: bool = False
    max_users: int = 1
    ai_credits: int = 0
    support_level: str = "community"
    color_scheme: str = "gray"
    
    def __post_init__(self):
        if self.features is None:
            self.features = []

class PricingManager:
    """
    Professional pricing and subscription tier management system
    """
    
    def __init__(self, db_session):
        self.db = db_session
        self.tiers = self.load_pricing_tiers()
        self.stripe_enabled = is_feature_enabled('stripe_integration')
        
        # Initialize Stripe safely
        if self.stripe_enabled:
            try:
                stripe.api_key = os.getenv('STRIPE_SECRET_KEY', '')
                if not stripe.api_key:
                    logger.warning("Stripe secret key not configured")
                    self.stripe_enabled = False
            except Exception as e:
                logger.warning(f"Stripe initialization failed: {e}")
                self.stripe_enabled = False
    
    def load_pricing_tiers(self) -> Dict[str, PricingTierData]:
        """Load pricing tiers from database or create defaults"""
        try:
            tiers = {}
            
            # Try to load from database first
            db_tiers = None
            try:
                if self.db and PricingTierModel and hasattr(PricingTierModel, 'query'):
                    db_tiers = PricingTierModel.query.all()
            except Exception as e:
                logger.debug(f"Could not load pricing tiers from database: {e}")
                db_tiers = None

            if db_tiers:
                for db_tier in db_tiers:
                    features = self.get_tier_features(db_tier.id)
                    tier = PricingTierData(
                        id=db_tier.id,
                        name=db_tier.name,
                        description=db_tier.description,
                        monthly_price=db_tier.monthly_price,
                        yearly_price=db_tier.yearly_price,
                        currency=db_tier.currency,
                        stripe_monthly_price_id=getattr(db_tier, 'stripe_monthly_price_id', None),
                        stripe_yearly_price_id=getattr(db_tier, 'stripe_yearly_price_id', None),
                        features=features,
                        popular=getattr(db_tier, 'popular', False),
                        recommended=getattr(db_tier, 'recommended', False),
                        max_users=getattr(db_tier, 'max_users', 1),
                        ai_credits=getattr(db_tier, 'ai_credits', 0),
                        support_level=getattr(db_tier, 'support_level', "community"),
                        color_scheme=getattr(db_tier, 'color_scheme', "gray")
                    )

                    tiers[db_tier.id] = tier
                return tiers
            else:
                # Create default pricing tiers
                return self.create_default_tiers()
                
        except Exception as e:
            logger.error(f"Error loading pricing tiers: {e}")
            return self.create_default_tiers()
    
    def create_default_tiers(self) -> Dict[str, PricingTierData]:
        """Create default pricing tiers"""
        tiers = {}
        
        # Free Tier
        free_tier = PricingTierData(
            id="free",
            name="Free",
            description="Perfect for getting started",
            monthly_price=0,
            yearly_price=0,
            currency="USD",
            color_scheme="gray",
            features=[
                PlanFeature("50 AI Summaries/Month", "Basic email summarization", True),
                PlanFeature("Standard Support", "Community forum access", True),
                PlanFeature("Basic Analytics", "Simple usage statistics", True),
                PlanFeature("1 User Account", "Single user access", True),
                PlanFeature("Email Notifications", "Basic alert system", True),
                PlanFeature("7-Day History", "Limited email history", True),
                PlanFeature("Standard Processing", "Normal AI processing speed", True),
                PlanFeature("Basic Export", "CSV export functionality", True),
            ]
        )

        tiers["free"] = free_tier
        
        # Pro Tier
        pro_tier = PricingTierData(
            id="pro",
            name="Professional",
            description="For power users and professionals",
            monthly_price=9.99,
            yearly_price=99.99,  # ~2 months free
            currency="USD",
            popular=True,
            color_scheme="blue",
            max_users=3,
            ai_credits=1000,
            support_level="priority",
            features=[

                PlanFeature("Unlimited AI Summaries", "No monthly limits", True, highlight=True),
                PlanFeature("Priority Support", "24-48 hour response time", True),
                PlanFeature("Advanced Analytics", "Detailed usage insights", True),
                PlanFeature("Up to 3 Users", "Small team collaboration", True),
                PlanFeature("Custom Notifications", "Smart alert system", True),
                PlanFeature("90-Day History", "Extended email history", True),
                PlanFeature("Priority Processing", "Faster AI processing", True, highlight=True),
                PlanFeature("Advanced Export", "PDF & JSON exports", True),
                PlanFeature("Email Templates", "Save and reuse templates", True),
                PlanFeature("API Access", "Basic API integration", True),
                PlanFeature("Custom Integrations", "Connect with other tools", True),
            ]
        )
        tiers["pro"] = pro_tier
        
        # Business Tier
        business_tier = PricingTierData(
            id="business",
            name="Business",
            description="For teams and organizations",
            monthly_price=24.99,
            yearly_price=249.99,  # ~2 months free
            currency="USD",
            recommended=True,
            color_scheme="purple",
            max_users=10,
            ai_credits=5000,
            support_level="dedicated",
            features=[
                PlanFeature("Everything in Pro", "All professional features", True),
                PlanFeature("Dedicated Support", "24/7 premium support", True, highlight=True),
                PlanFeature("Team Management", "Advanced user management", True),
                PlanFeature("Up to 10 Users", "Team collaboration", True),
                PlanFeature("Custom Branding", "White-label options", True),
                PlanFeature("1-Year History", "Extended data retention", True),
                PlanFeature("Ultra-Fast Processing", "Highest priority", True, highlight=True),
                PlanFeature("Custom Export", "Tailored data exports", True),
                PlanFeature("Advanced API", "Full API access", True),
                PlanFeature("SLA Guarantee", "99.9% uptime SLA", True),
                PlanFeature("Custom Integrations", "Tailored integrations", True),
                PlanFeature("Training Sessions", "Team onboarding", True),
            ]
        )
        tiers["business"] = business_tier
        
        # Enterprise Tier
        enterprise_tier = PricingTierData(
            id="enterprise",
            name="Enterprise",
            description="Custom solutions for large organizations",
            monthly_price=99.99,
            yearly_price=999.99,  # ~2 months free
            currency="USD",
            color_scheme="green",
            max_users=100,
            ai_credits=25000,
            support_level="enterprise",
            features=[
                PlanFeature("Everything in Business", "All business features", True),
                PlanFeature("Unlimited Users", "Company-wide access", True, highlight=True),
                PlanFeature("Dedicated Account Manager", "Personalized support", True),
                PlanFeature("Custom AI Training", "Tailored AI models", True, highlight=True),
                PlanFeature("On-Premise Deployment", "Self-hosted option", True),
                PlanFeature("Unlimited History", "Full data retention", True),
                PlanFeature("Custom Security", "Enhanced security features", True),
                PlanFeature("Advanced Analytics", "Custom reporting", True),
                PlanFeature("API Rate Limits", "Higher API limits", True),
                PlanFeature("Custom Contracts", "Flexible agreements", True),
                PlanFeature("Training & Onboarding", "Comprehensive support", True),
                PlanFeature("Custom Development", "Tailored features", True),
            ]
        )
        tiers["enterprise"] = enterprise_tier
        
        # Save to database
        self.save_tiers_to_db(tiers)
        
        return tiers
    
    def save_tiers_to_db(self, tiers: Dict[str, PricingTierData]):
        """Save pricing tiers to database"""
        try:
            for tier_id, tier in tiers.items():
                db_tier = None
                try:
                    if self.db and PricingTierModel and hasattr(PricingTierModel, 'query'):
                        db_tier = PricingTierModel.query.filter_by(id=tier_id).first()
                except Exception as e:
                    logger.debug(f"Could not query tier {tier_id}: {e}")
                    db_tier = None

                if not db_tier and self.db and PricingTierModel:
                    try:
                        db_tier = PricingTierModel(
                            id=tier_id,
                            name=tier.name,
                            description=tier.description,
                            monthly_price=tier.monthly_price,
                            yearly_price=tier.yearly_price,
                            currency=tier.currency,
                            popular=tier.popular,
                            recommended=tier.recommended,
                            max_users=tier.max_users,
                            ai_credits=tier.ai_credits,
                            support_level=tier.support_level,
                            color_scheme=tier.color_scheme
                        )
                        self.db.session.add(db_tier)
                    except Exception as e:
                        logger.error(f"Error creating tier {tier_id} in database: {e}")
                        continue
                
                # Save features
                for feature in tier.features:
                    db_feature = None
                    try:
                        if self.db and FeatureModel and hasattr(FeatureModel, 'query'):
                            db_feature = FeatureModel.query.filter_by(
                                tier_id=tier_id,
                                name=feature.name
                            ).first()
                    except Exception as e:
                        logger.debug(f"Could not query feature {feature.name}: {e}")
                        db_feature = None

                    if not db_feature and self.db and FeatureModel:
                        try:
                            db_feature = FeatureModel(
                                tier_id=tier_id,
                                name=feature.name,
                                description=feature.description,
                                enabled=feature.enabled,
                                tooltip=feature.tooltip,
                                highlight=feature.highlight
                            )
                            self.db.session.add(db_feature)
                        except Exception as e:
                            logger.error(f"Error creating feature {feature.name}: {e}")
                            continue
            
            if self.db:
                self.db.session.commit()
            logger.info("Pricing tiers saved to database")
            
        except Exception as e:
            logger.error(f"Error saving tiers to database: {e}")
            if self.db:
                try:
                    self.db.session.rollback()
                except Exception:
                    pass
    
    def get_tier_features(self, tier_id: str) -> List[PlanFeature]:
        """Get features for a specific tier"""
        try:
            features = []
            db_features = None
            try:
                if self.db and FeatureModel and hasattr(FeatureModel, 'query'):
                    db_features = FeatureModel.query.filter_by(tier_id=tier_id).all()
            except Exception as e:
                logger.debug(f"Could not load features for tier {tier_id}: {e}")
                db_features = []
            
            if db_features:
                for db_feature in db_features:
                    feature = PlanFeature(
                        name=db_feature.name,
                        description=db_feature.description,
                        enabled=db_feature.enabled,
                        tooltip=getattr(db_feature, 'tooltip', ''),
                        highlight=getattr(db_feature, 'highlight', False)
                    )
                    features.append(feature)
            
            return features
            
        except Exception as e:
            logger.error(f"Error getting tier features: {e}")
            return []
    
    def get_tier(self, tier_id: str) -> Optional[PricingTierData]:
        """Get a specific pricing tier"""
        return self.tiers.get(tier_id)
    
    def get_all_tiers(self) -> List[PricingTierData]:
        """Get all pricing tiers"""
        return list(self.tiers.values())
    
    def get_available_tiers(self) -> List[PricingTierData]:
        """Get tiers available for purchase"""
        return [tier for tier in self.tiers.values() if tier.id != "free"]
    
    def calculate_yearly_savings(self, tier_id: str) -> float:
        """Calculate yearly savings percentage"""
        tier = self.get_tier(tier_id)
        if not tier or tier.monthly_price == 0:
            return 0
        
        yearly_cost = tier.monthly_price * 12
        actual_yearly = tier.yearly_price
        savings = ((yearly_cost - actual_yearly) / yearly_cost) * 100
        
        return round(savings, 1)
    
    def get_recommended_tier(self) -> PricingTierData:
        """Get the recommended tier for upsell"""
        for tier in self.tiers.values():
            if tier.recommended:
                return tier
        return self.tiers.get("pro", list(self.tiers.values())[0])
    
    def get_popular_tier(self) -> PricingTierData:
        """Get the most popular tier"""
        for tier in self.tiers.values():
            if tier.popular:
                return tier
        return self.tiers.get("pro", list(self.tiers.values())[0])
    
    def create_stripe_products(self):
        """Create Stripe products for all tiers"""
        if not self.stripe_enabled:
            logger.warning("Stripe integration disabled")
            return
        
        
        try:
            for tier_id, tier in self.tiers.items():
                if tier_id == "free":
                    continue  # Skip free tier 
                
                # Create product using Stripe API directly
                try:
                    product = stripe.Product.create(
                        name=f"{tier.name} - AI Summarizer",
                        description=tier.description
                    )
                    
                    # Create monthly price
                    monthly_price = stripe.Price.create(
                        product=product.id,
                        unit_amount=int(tier.monthly_price * 100),  # Convert to cents
                        currency=tier.currency.lower(),
                        recurring={'interval': 'month'}
                    )
                    
                    # Create yearly price
                    yearly_price = stripe.Price.create(
                        product=product.id,
                        unit_amount=int(tier.yearly_price * 100),  # Convert to cents
                        currency=tier.currency.lower(),
                        recurring={'interval': 'year'}
                    )
                    
                    # Update tier with Stripe IDs
                    tier.stripe_monthly_price_id = monthly_price.id
                    tier.stripe_yearly_price_id = yearly_price.id
                    
                    # Update database
                    db_tier = None
                    try:
                        if self.db and PricingTierModel and hasattr(PricingTierModel, 'query'):
                            db_tier = PricingTierModel.query.filter_by(id=tier_id).first()
                    except Exception as e:
                        logger.debug(f"Could not query tier {tier_id} for update: {e}")
                        db_tier = None

                    if db_tier:
                        db_tier.stripe_monthly_price_id = monthly_price.id
                        db_tier.stripe_yearly_price_id = yearly_price.id
                    # Commit changes
                    logger.info(f"Created Stripe products for {tier.name}")
                    
                except Exception as e:
                    logger.error(f"Error creating Stripe product for {tier.name}: {e}")
                    continue
            
            if self.db:
                self.db.session.commit()
            logger.info("All Stripe products created successfully")
            
        except Exception as e:
            logger.error(f"Error creating Stripe products: {e}")
            if self.db:
                try:
                    self.db.session.rollback()
                except Exception:
                    pass
    
    def get_tier_by_stripe_price(self, stripe_price_id: str) -> Optional[PricingTierData]:
        """Get pricing tier by Stripe price ID"""
        for tier in self.tiers.values():
            if (tier.stripe_monthly_price_id == stripe_price_id or 
                tier.stripe_yearly_price_id == stripe_price_id):
                return tier
        return None
    
    def validate_tier_upgrade(self, current_tier: str, target_tier: str) -> Dict[str, Any]:
        """Validate if a tier upgrade is allowed"""
        tier_order = ["free", "pro", "business", "enterprise"]
        
        try:
            current_index = tier_order.index(current_tier)
            target_index = tier_order.index(target_tier)
            
            if target_index > current_index:
                return {
                    "valid": True,
                    "type": "upgrade",
                    "message": "Upgrade allowed"
                }
            elif target_index < current_index:
                return {
                    "valid": True,
                    "type": "downgrade",
                    "message": "Downgrade allowed"
                }
            else:
                return {
                    "valid": False,
                    "type": "same_tier",
                    "message": "Already on this tier"
                }
                
        except ValueError:
            return {
                "valid": False,
                "type": "invalid_tier",
                "message": "Invalid tier specified"
            }
    
    def get_tier_limits(self, tier_id: str) -> Dict[str, Any]:
        """Get usage limits for a tier"""
        tier = self.get_tier(tier_id)
        if not tier:
            return {}
        
        return {
            "max_users": tier.max_users,
            "ai_credits": tier.ai_credits,
            "support_level": tier.support_level,
            "unlimited_summaries": tier.id != "free"
        }
    
    def get_feature_comparison(self) -> List[Dict[str, Any]]:
        """Get feature comparison across all tiers"""
        features = []
        all_tiers = self.get_all_tiers()
        
        # Get unique features across all tiers
        all_feature_names = set()
        for tier in all_tiers:
            for feature in tier.features:
                all_feature_names.add(feature.name)
        
        # Build comparison matrix
        for feature_name in sorted(all_feature_names):
            feature_data = {
                "name": feature_name,
                "tiers": {}
            }
            
            for tier in all_tiers:
                # Find feature in this tier
                tier_feature = next(
                    (f for f in tier.features if f.name == feature_name), 
                    None
                )
                feature_data["tiers"][tier.id] = {
                    "enabled": tier_feature.enabled if tier_feature else False,
                    "highlight": tier_feature.highlight if tier_feature else False,
                    "description": tier_feature.description if tier_feature else ""
                }
            
            features.append(feature_data)
        
        return features

# Global pricing manager instance
pricing_manager = None

def get_pricing_manager():
    """Get or create pricing manager instance"""
    global pricing_manager
    if pricing_manager is None and db:
        pricing_manager = PricingManager(db)
    return pricing_manager

# =======================
# PRICING ROUTES
# =======================

@pricing_bp.route('/')
def pricing_page():
    """Main pricing page"""
    if not is_feature_enabled('subscriptions'):
        return redirect(url_for('index'))
    
    pricing_manager = get_pricing_manager()
    if not pricing_manager:
        flash('Pricing system not available', 'error')
        return redirect(url_for('index'))
        
    tiers = pricing_manager.get_all_tiers()
    feature_comparison = pricing_manager.get_feature_comparison()
    
    return render_template('pricing/pricing.html',
                         tiers=tiers,
                         feature_comparison=feature_comparison,
                         current_user=current_user)

@pricing_bp.route('/tiers')
@login_required
def manage_tiers():
    """Admin tier management page"""
    if not current_user.is_admin:
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    pricing_manager = get_pricing_manager()
    if not pricing_manager:
        flash('Pricing system not available', 'error')
        return redirect(url_for('dashboard'))
        
    tiers = pricing_manager.get_all_tiers()
    
    return render_template('admin/pricing_tiers.html',
                         tiers=tiers,
                         current_user=current_user)


@pricing_bp.route('/api/tiers')
def get_tiers_api():
    """API endpoint to get pricing tiers"""
    pricing_manager = get_pricing_manager()
    if not pricing_manager:
        return jsonify({'success': False, 'message': 'Pricing system not available'}), 500
        
    tiers = pricing_manager.get_all_tiers()
    
    # Convert to serializable format
    tiers_data = []
    for tier in tiers:
        tier_data = {
            'id': tier.id,
            'name': tier.name,
            'description': tier.description,
            'monthly_price': tier.monthly_price,
            'yearly_price': tier.yearly_price,
            'currency': tier.currency,
            'popular': tier.popular,
            'recommended': tier.recommended,
            'max_users': tier.max_users,
            'ai_credits': tier.ai_credits,
            'support_level': tier.support_level,
            'color_scheme': tier.color_scheme,
            'yearly_savings': pricing_manager.calculate_yearly_savings(tier.id),
            'features': [
                {
                    'name': f.name,
                    'description': f.description,
                    'enabled': f.enabled,
                    'tooltip': f.tooltip,
                    'highlight': f.highlight
                } for f in tier.features
            ]
        }
        tiers_data.append(tier_data)
    
    return jsonify({
        'success': True,
        'tiers': tiers_data
    })

@pricing_bp.route('/api/tiers/<tier_id>')
def get_tier_api(tier_id):
    """API endpoint to get specific tier"""
    pricing_manager = get_pricing_manager()
    if not pricing_manager:
        return jsonify({'success': False, 'message': 'Pricing system not available'}), 500
        
    tier = pricing_manager.get_tier(tier_id)
    
    if not tier:
        return jsonify({
            'success': False,
            'message': 'Tier not found'
        }), 404
    
    tier_data = {

        'id': tier.id,
        'name': tier.name,
        'description': tier.description,
        'monthly_price': tier.monthly_price,
        'yearly_price': tier.yearly_price,
        'currency': tier.currency,
        'popular': tier.popular,
        'recommended': tier.recommended,
        'max_users': tier.max_users,
        'ai_credits': tier.ai_credits,
        'support_level': tier.support_level,
        'color_scheme': tier.color_scheme,
        'yearly_savings': pricing_manager.calculate_yearly_savings(tier.id),
        'features': [

            {
                'name': f.name,
                'description': f.description,
                'enabled': f.enabled,
                'tooltip': f.tooltip,
                'highlight': f.highlight
            } for f in tier.features
        ]
    }
    
    return jsonify({
        'success': True,
        'tier': tier_data
    })

@pricing_bp.route('/api/tiers/<tier_id>/limits')
@login_required
def get_tier_limits_api(tier_id):
    """API endpoint to get tier limits"""
    pricing_manager = get_pricing_manager()
    if not pricing_manager:
        return jsonify({'success': False, 'message': 'Pricing system not available'}), 500
        
    limits = pricing_manager.get_tier_limits(tier_id)
    
    return jsonify({
        'success': True,
        'limits': limits
    })

@pricing_bp.route('/api/validate-upgrade', methods=['POST'])
@login_required
def validate_upgrade():
    """Validate tier upgrade/downgrade"""
    try:

        data = request.get_json()
        current_tier = data.get('current_tier', 'free')
        target_tier = data.get('target_tier')
        
        if not target_tier:
            return jsonify({
                'success': False,
                'message': 'Target tier required'
            }), 400
        
        pricing_manager = get_pricing_manager()
        if not pricing_manager:
            return jsonify({'success': False, 'message': 'Pricing system not available'}), 500
            
        validation = pricing_manager.validate_tier_upgrade(current_tier, target_tier)
        
        return jsonify({
            'success': True,
            'validation': validation
        })
        
    except Exception as e:
        logger.error(f"Upgrade validation error: {e}")
        return jsonify({
            'success': False,
            'message': 'Validation failed'
        }), 500

# =======================
# INITIALIZATION
# =======================

def initialize_pricing_system(app):
    """Initialize pricing system with Flask app"""
    global pricing_manager
    
    try:
        with app.app_context():
            pricing_manager = PricingManager(db)
            
            # Create Stripe products if enabled
            if (is_feature_enabled('stripe_integration') and 
                is_feature_enabled('subscriptions')):
                pricing_manager.create_stripe_products()
            
            app.logger.info(" Pricing system initialized successfully")
    except Exception as e:
        app.logger.error(f"Failed to initialize pricing system: {e}")

# Export the blueprint
def get_pricing_blueprint():
    """Get the pricing blueprint for registration"""
    return pricing_bp

if __name__ == "__main__":
    print(" Professional Pricing Tiers System")
    print("=" * 50)
    print("Tiers Available:")
    print(" Free Tier - $0/month")
    print(" Professional - $9.99/month (Most Popular)")
    print(" Business - $24.99/month (Recommended)")
    print(" Enterprise - $99.99/month")
    print("\nFeatures:")
    print(" Dynamic Tier Management")
    print(" Stripe Integration")
    print(" Feature Comparison")
    print(" Upgrade Validation")
    print(" Usage Limits")
    print(" Admin Controls")
    print("\n Ready to maximize your revenue!")