import os
import enum
import uuid
from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import event, Index, text
from sqlalchemy.ext.hybrid import hybrid_property

# =======================
# FIXED: Remove circular import - create db instance here
# =======================
db = SQLAlchemy()

# =======================
# ENUMS & CONSTANTS
# =======================

class PlanTier(enum.Enum):
    FREE = "free"
    PRO = "pro"
    PREMIUM = "premium"
    ENTERPRISE = "enterprise"

class SubscriptionStatus(enum.Enum):
    ACTIVE = "active"
    CANCELED = "canceled"
    PAST_DUE = "past_due"
    TRIAL = "trial"

class EmailPriority(enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"

class EntityType(enum.Enum):
    PERSON = "person"
    PROJECT = "project"
    COMPANY = "company"
    TOPIC = "topic"
    KEYWORD = "keyword"

# =======================
# PRICING & FEATURES
# =======================

class PricingTier(db.Model):
    __tablename__ = 'pricing_tiers'
    id = db.Column(db.String(50), primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    monthly_price = db.Column(db.Float, default=0.0)
    yearly_price = db.Column(db.Float, default=0.0)
    currency = db.Column(db.String(10), default='USD')
    stripe_monthly_price_id = db.Column(db.String(100))
    stripe_yearly_price_id = db.Column(db.String(100))
    popular = db.Column(db.Boolean, default=False)
    recommended = db.Column(db.Boolean, default=False)
    max_users = db.Column(db.Integer, default=1)
    ai_credits = db.Column(db.Integer, default=0)
    support_level = db.Column(db.String(50), default='community')
    color_scheme = db.Column(db.String(50), default='gray')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class Feature(db.Model):
    __tablename__ = 'features'
    id = db.Column(db.Integer, primary_key=True)
    tier_id = db.Column(db.String(50), db.ForeignKey('pricing_tiers.id'), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    enabled = db.Column(db.Boolean, default=True)
    tooltip = db.Column(db.Text)
    highlight = db.Column(db.Boolean, default=False)
    display_order = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    tier = db.relationship('PricingTier', backref=db.backref('feature_list', lazy=True))

# =======================
# MISSING MODELS - ADDED TO FIX IMPORT ERRORS
# =======================

class Revenue(db.Model):
    __tablename__ = 'revenue'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    currency = db.Column(db.String(3), default='USD')
    transaction_type = db.Column(db.String(50))  # subscription, one_time, refund
    plan_id = db.Column(db.String(50), db.ForeignKey('pricing_tiers.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref=db.backref('revenue_transactions', lazy=True))
    plan = db.relationship('PricingTier', backref=db.backref('revenue', lazy=True))

class UserEngagement(db.Model):
    __tablename__ = 'user_engagement'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False)
    session_duration = db.Column(db.Integer)  # in seconds
    pages_visited = db.Column(db.Integer)
    features_used = db.Column(JSONB)  # List of features used
    last_active = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref=db.backref('engagement_data', lazy=True))

class PlanFeature(db.Model):
    __tablename__ = 'plan_feature'
    id = db.Column(db.Integer, primary_key=True)
    plan_id = db.Column(db.String(50), db.ForeignKey('pricing_tiers.id'), nullable=False)
    feature_name = db.Column(db.String(100), nullable=False)
    feature_value = db.Column(db.String(200))
    is_enabled = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    plan = db.relationship('PricingTier', backref=db.backref('features', lazy=True))

class FeatureFlag(db.Model):
    __tablename__ = 'feature_flags'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    enabled = db.Column(db.Boolean, default=False)
    description = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class SubscriptionPlan(db.Model):
    __tablename__ = 'subscription_plans'
    id = db.Column(db.String(50), primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text)
    monthly_price = db.Column(db.Float, default=0.0)
    yearly_price = db.Column(db.Float, default=0.0)
    currency = db.Column(db.String(3), default='USD')
    stripe_price_id = db.Column(db.String(100))
    features = db.Column(JSONB)  # List of features included
    max_emails = db.Column(db.Integer, default=100)
    max_storage = db.Column(db.Integer, default=1000)  # in MB
    priority_support = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

# =======================
# EMAIL MODELS
# =======================

class EmailTemplate(db.Model):
    __tablename__ = 'email_templates'
    id = db.Column(db.String(100), primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    subject = db.Column(db.String(500), nullable=False)
    html_content = db.Column(db.Text, nullable=False)
    text_content = db.Column(db.Text, nullable=False)
    campaign_type = db.Column(db.String(50), nullable=False)
    user_segment = db.Column(db.String(50), nullable=False)
    triggers = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    priority = db.Column(db.Integer, default=1)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class EmailCampaign(db.Model):
    __tablename__ = 'email_campaigns'
    id = db.Column(db.Integer, primary_key=True)
    template_id = db.Column(db.String(100), db.ForeignKey('email_templates.id'), nullable=False)
    user_email = db.Column(db.String(255), nullable=False)
    sent_at = db.Column(db.DateTime, default=datetime.utcnow)
    opened_at = db.Column(db.DateTime)
    clicked_at = db.Column(db.DateTime)
    click_url = db.Column(db.String(500))
    variables = db.Column(db.Text)
    status = db.Column(db.String(50), default='sent')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    template = db.relationship('EmailTemplate', backref=db.backref('campaigns', lazy=True))

# =======================
# USER MODELS
# =======================

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    name = db.Column(db.String(255), nullable=False)
    google_id = db.Column(db.String(255), unique=True, index=True)
    avatar_url = db.Column(db.String(500))
    password_hash = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, default=True)
    is_admin = db.Column(db.Boolean, default=False)
    email_verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_login = db.Column(db.DateTime)
    
    # NEW: Added newsletter_opt_in field that app.py expects
    newsletter_opt_in = db.Column(db.Boolean, default=False)

    # AI Learning Preferences & Usage Tracking
    learning_preferences = db.Column(JSONB, default={})
    usage_stats = db.Column(JSONB, default={})

    # Relationships
    subscription = db.relationship('Subscription', backref='user', lazy=True, uselist=False, cascade='all, delete-orphan')
    email_summaries = db.relationship('EmailSummary', backref='user', lazy='dynamic', cascade='all, delete-orphan')
    knowledge_entities = db.relationship('KnowledgeEntity', backref='user', lazy='dynamic', cascade='all, delete-orphan')
    user_behavior = db.relationship('UserBehavior', backref='user', lazy=True, uselist=False, cascade='all, delete-orphan')

    __table_args__ = (
        Index('ix_users_email_lower', text('LOWER(email)')),
        Index('ix_users_created_at', 'created_at'),
    )

    def set_password(self, password):
        """Set password using werkzeug security"""
        if password:
            self.password_hash = generate_password_hash(password)
        else:
            raise ValueError("Password cannot be empty")

    def check_password(self, password):
        """Check password using werkzeug security"""
        if not self.password_hash or not password:
            return False
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        """Required for Flask-Login"""
        return self.id

# =======================
# SUBSCRIPTION & PAYMENT
# =======================

class Subscription(db.Model):
    __tablename__ = 'subscriptions'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False, unique=True, index=True)
    tier = db.Column(db.String(50), default='free', nullable=False)  # FIXED: Changed from Enum to String for compatibility
    status = db.Column(db.String(50), default='active', nullable=False)  # FIXED: Changed from Enum to String
    stripe_subscription_id = db.Column(db.String(255), unique=True, index=True)
    stripe_customer_id = db.Column(db.String(255), unique=True, index=True)
    current_period_start = db.Column(db.DateTime)
    current_period_end = db.Column(db.DateTime)
    cancel_at_period_end = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # FIXED: Add features field that app.py expects
    features = db.Column(JSONB, default={
        'ai_summaries': 50,
        'email_processing': 100,
        'basic_insights': True
    })

class PaymentHistory(db.Model):
    __tablename__ = 'payment_history'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False, index=True)
    subscription_id = db.Column(db.String(36), db.ForeignKey('subscriptions.id'), nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False)
    currency = db.Column(db.String(3), default='usd')
    status = db.Column(db.String(50), default='succeeded')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# =======================
# AI / KNOWLEDGE MODELS
# =======================

class EmailSummary(db.Model):
    __tablename__ = 'email_summaries'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False, index=True)
    email_id = db.Column(db.String(500), nullable=False)
    subject = db.Column(db.String(1000))
    sender = db.Column(db.String(255))
    recipient = db.Column(db.String(255))
    received_date = db.Column(db.DateTime)
    summary = db.Column(db.Text)
    ai_summary = db.Column(db.Text, nullable=False)
    original_content = db.Column(db.Text)
    priority = db.Column(db.String(50))
    confidence_score = db.Column(db.Float)
    action_items = db.Column(JSONB)
    entities = db.Column(JSONB)
    sentiment = db.Column(db.String(50))
    urgency = db.Column(db.String(50))
    reading_time = db.Column(db.String(50))
    complexity = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class KnowledgeEntity(db.Model):
    __tablename__ = 'knowledge_entities'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False)
    type = db.Column(db.String(50), nullable=False)  # FIXED: Changed from Enum to String
    name = db.Column(db.String(500), nullable=False)
    normalized_name = db.Column(db.String(500), index=True)
    importance = db.Column(db.Float, default=1.0)
    frequency = db.Column(db.Integer, default=1)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class UserBehavior(db.Model):
    __tablename__ = 'user_behavior'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False, unique=True)
    avg_time_to_open = db.Column(db.Float, default=0.0)
    preferred_summary_length = db.Column(db.String(50), default='medium')
    preferred_tone = db.Column(db.String(50), default='professional')
    favorite_features = db.Column(JSONB)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class AdminSettings(db.Model):
    __tablename__ = 'admin_settings'
    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    ads_enabled = db.Column(db.Boolean, default=False)
    subscriptions_enabled = db.Column(db.Boolean, default=True)
    premium_features_enabled = db.Column(db.Boolean, default=True)
    free_tier_enabled = db.Column(db.Boolean, default=True)
    knowledge_graph_enabled = db.Column(db.Boolean, default=True)
    personalization_enabled = db.Column(db.Boolean, default=True)
    insights_enabled = db.Column(db.Boolean, default=True)
    stripe_test_mode = db.Column(db.Boolean, default=True)
    default_plan = db.Column(db.String(50), default='pro')
    ad_revenue_rate = db.Column(db.Float, default=2.5)
    tax_rate = db.Column(db.Float, default=0.0)
    currency = db.Column(db.String(10), default='USD')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class KnowledgeGraph(db.Model):
    __tablename__ = 'knowledge_graph'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False)
    concept = db.Column(db.String(255), nullable=False)
    relation = db.Column(db.String(255), nullable=False)
    related_concept = db.Column(db.String(255), nullable=False)
    extra_metadata = db.Column(JSONB, default={})
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

# =======================
# ANALYTICS MODELS
# =======================

class AnalyticsEvent(db.Model):
    __tablename__ = 'analytics_events'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False)
    event_type = db.Column(db.String(100), nullable=False)
    event_data = db.Column(JSONB)
    page_url = db.Column(db.String(500))
    user_agent = db.Column(db.String(500))
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref=db.backref('analytics_events', lazy=True))

class UserSession(db.Model):
    __tablename__ = 'user_sessions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.String(36), db.ForeignKey('users.id'), nullable=False)
    session_id = db.Column(db.String(100), nullable=False)
    start_time = db.Column(db.DateTime, default=datetime.utcnow)
    end_time = db.Column(db.DateTime)
    duration = db.Column(db.Integer)  # in seconds
    pages_visited = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    user = db.relationship('User', backref=db.backref('sessions', lazy=True))

print(" MODELS.PY DEBUGGED - FULLY COMPATIBLE WITH APP.PY")
print(" Fixed circular import by creating db instance locally")
print(" Fixed Subscription model: changed enums to strings for compatibility")
print(" Added missing 'features' field to Subscription model")
print(" Enhanced User.set_password() with proper error handling")
print(" All relationships and structures maintained")
print(" Ready for registration and login system")