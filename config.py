import os
from dotenv import load_dotenv
import secrets
from datetime import timedelta
from typing import Dict, Any


class Config:
    """
    Gmail AI Summarizer Configuration
    Production-ready configuration with all discussed features
    """
    
    # =======================
    # BASIC APPLICATION CONFIG
    # =======================
    APP_NAME = "Gmail AI Summarizer"
    APP_VERSION = "1.0.0"
    SECRET_KEY = os.environ.get('SECRET_KEY', secrets.token_hex(32))
    
    # =======================
    # DATABASE CONFIGURATION
    # =======================
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL', 
        'sqlite:///app.db'
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_recycle': 300,
        'pool_pre_ping': True
    }
    
    # =======================
    # SECURITY CONFIGURATION
    # =======================
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'False').lower() == 'true'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)
    
    # Rate limiting
    RATELIMIT_ENABLED = True
    RATELIMIT_STORAGE_URL = os.environ.get('REDIS_URL', 'memory://')
    
    # =======================
    # MONETIZATION CONFIGURATION
    # =======================
    # Stripe Payments
    STRIPE_PUBLISHABLE_KEY = os.environ.get('STRIPE_PUBLISHABLE_KEY', '')
    STRIPE_SECRET_KEY = os.environ.get('STRIPE_SECRET_KEY', '')
    STRIPE_WEBHOOK_SECRET = os.environ.get('STRIPE_WEBHOOK_SECRET', '')
    
    # Subscription Plans (in cents)
    SUBSCRIPTION_PLANS = {
        'free': {
            'price': 0,
            'email_limit': 50,
            'features': ['basic_summaries', 'email_dashboard']
        },
        'pro': {
            'price': 999,  # $9.99
            'email_limit': 1000,
            'features': ['advanced_summaries', 'priority_support', 'action_extraction']
        },
        'premium': {
            'price': 2499,  # $24.99
            'email_limit': 10000,
            'features': ['unlimited_summaries', 'team_features', 'api_access', 'custom_models']
        }
    }
    
    # Monetization Toggles (Admin Controlled)
    ENABLE_SUBSCRIPTIONS = os.environ.get('ENABLE_SUBSCRIPTIONS', 'True').lower() == 'true'
    ENABLE_ADS = os.environ.get('ENABLE_ADS', 'False').lower() == 'true'
    ENABLE_AFFILIATE_MARKETING = os.environ.get('ENABLE_AFFILIATE_MARKETING', 'False').lower() == 'true'
    
    # =======================
    # AI & ML CONFIGURATION
    # =======================
    # OpenAI
    OPENAI_API_KEY = os.environ.get('OPENAI_API_KEY', '')
    OPENAI_MODEL = os.environ.get('OPENAI_MODEL', 'gpt-3.5-turbo')
    OPENAI_MAX_TOKENS = int(os.environ.get('OPENAI_MAX_TOKENS', '150'))
    OPENAI_TEMPERATURE = float(os.environ.get('OPENAI_TEMPERATURE', '0.3'))
    
    # Google Gemini (Fallback)
    GOOGLE_GEMINI_API_KEY = os.environ.get('GOOGLE_GEMINI_API_KEY', '')
    
    # Self-Learning Configuration
    ENABLE_KNOWLEDGE_GRAPH = os.environ.get('ENABLE_KNOWLEDGE_GRAPH', 'True').lower() == 'true'
    ENABLE_PERSONALIZATION = os.environ.get('ENABLE_PERSONALIZATION', 'True').lower() == 'true'
    MAX_LEARNING_ENTITIES = int(os.environ.get('MAX_LEARNING_ENTITIES', '1000'))
    
    # AI Summary Settings
    SUMMARY_MAX_LENGTH = int(os.environ.get('SUMMARY_MAX_LENGTH', '200'))
    ENABLE_ACTION_EXTRACTION = os.environ.get('ENABLE_ACTION_EXTRACTION', 'True').lower() == 'true'
    ENABLE_PRIORITY_SCORING = os.environ.get('ENABLE_PRIORITY_SCORING', 'True').lower() == 'true'
    
    # =======================
    # GOOGLE APIs CONFIGURATION
    # =======================
    GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')
    GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')
    
    # OAuth Scopes
    GOOGLE_SCOPES = [
        'https://www.googleapis.com/auth/gmail.readonly',
        'https://www.googleapis.com/auth/userinfo.profile',
        'https://www.googleapis.com/auth/userinfo.email'
    ]
    
    # =======================
    # PERFORMANCE & CACHING
    # =======================
    # Redis Configuration
    REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
    
    # Caching
    CACHE_TYPE = 'RedisCache'
    CACHE_DEFAULT_TIMEOUT = 300
    CACHE_REDIS_URL = REDIS_URL
    
    # Background Tasks
    CELERY_BROKER_URL = REDIS_URL
    CELERY_RESULT_BACKEND = REDIS_URL
    
    # Email Processing
    EMAIL_BATCH_SIZE = int(os.environ.get('EMAIL_BATCH_SIZE', '10'))
    EMAIL_PROCESSING_TIMEOUT = int(os.environ.get('EMAIL_PROCESSING_TIMEOUT', '30'))
    
    # =======================
    # MONITORING & ANALYTICS
    # =======================
    # Sentry Error Tracking
    SENTRY_DSN = os.environ.get('SENTRY_DSN', '')
    
    # Analytics
    ENABLE_USAGE_ANALYTICS = os.environ.get('ENABLE_USAGE_ANALYTICS', 'True').lower() == 'true'
    ENABLE_REVENUE_ANALYTICS = os.environ.get('ENABLE_REVENUE_ANALYTICS', 'True').lower() == 'true'
    
    # Logging
    LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')
    LOG_FILE = os.environ.get('LOG_FILE', 'logs/app.log')
    LOG_MAX_SIZE = 10 * 1024 * 1024  # 10MB
    LOG_BACKUP_COUNT = 5
    
    # =======================
    # FEATURE TOGGLES
    # =======================
    # Admin Controls
    ENABLE_ADMIN_DASHBOARD = os.environ.get('ENABLE_ADMIN_DASHBOARD', 'True').lower() == 'true'
    ENABLE_MONETIZATION_TOGGLES = os.environ.get('ENABLE_MONETIZATION_TOGGLES', 'True').lower() == 'true'
    
    # User Features
    ENABLE_TEAM_FEATURES = os.environ.get('ENABLE_TEAM_FEATURES', 'False').lower() == 'true'
    ENABLE_API_ACCESS = os.environ.get('ENABLE_API_ACCESS', 'False').lower() == 'true'
    
    # =======================
    # EXTERNAL INTEGRATIONS
    # =======================
    # Email Marketing
    MAILCHIMP_API_KEY = os.environ.get('MAILCHIMP_API_KEY', '')
    MAILCHIMP_LIST_ID = os.environ.get('MAILCHIMP_LIST_ID', '')
    
    # Affiliate Marketing
    AMAZON_ASSOCIATE_TAG = os.environ.get('AMAZON_ASSOCIATE_TAG', '')
    
    # =======================
    # UI/UX CONFIGURATION
    # =======================
    BRAND_COLORS = {
        'primary': os.environ.get('PRIMARY_COLOR', '#4285f4'),
        'secondary': os.environ.get('SECONDARY_COLOR', '#34a853'),
        'accent': os.environ.get('ACCENT_COLOR', '#ea4335')
    }
    
    SUPPORT_EMAIL = os.environ.get('SUPPORT_EMAIL', 'support@yourapp.com')
    COMPANY_NAME = os.environ.get('COMPANY_NAME', 'Your Company Name')


class DevelopmentConfig(Config):
    """Development specific configuration"""
    DEBUG = True
    TESTING = False
    SQLALCHEMY_ECHO = False  # Set to True for SQL query logging


class TestingConfig(Config):
    """Testing specific configuration"""
    TESTING = True
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False


class ProductionConfig(Config):
    """Production specific configuration"""
    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = True
    
    # Production-specific optimizations
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_recycle': 300,
        'pool_pre_ping': True,
        'pool_size': 10,
        'max_overflow': 20
    }


# Configuration dictionary
config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}


def get_config() -> Config:
    """
    Get appropriate configuration based on environment
    """
    env = os.environ.get('FLASK_ENV', 'development')
    return config.get(env, config['default'])


# Helper functions for feature toggles
def is_feature_enabled(feature_name: str) -> bool:
    """
    Check if a specific feature is enabled
    """
    config_instance = get_config()
    feature_map = {
        'subscriptions': config_instance.ENABLE_SUBSCRIPTIONS,
        'ads': config_instance.ENABLE_ADS,
        'knowledge_graph': config_instance.ENABLE_KNOWLEDGE_GRAPH,
        'personalization': config_instance.ENABLE_PERSONALIZATION,
        'admin_dashboard': config_instance.ENABLE_ADMIN_DASHBOARD,
        'action_extraction': config_instance.ENABLE_ACTION_EXTRACTION,
        'priority_scoring': config_instance.ENABLE_PRIORITY_SCORING
    }
    return feature_map.get(feature_name, False)


def get_subscription_plan(plan_name: str) -> Dict[str, Any]:
    """
    Get subscription plan details
    """
    config_instance = get_config()
    return config_instance.SUBSCRIPTION_PLANS.get(plan_name, {})


# Export the current configuration
current_config = get_config()
