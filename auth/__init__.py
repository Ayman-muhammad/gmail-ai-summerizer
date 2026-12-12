"""
Gmail AI Summarizer - Utilities Package

Core utilities supporting the self-learning email summarization system.
Includes security, data processing, AI helpers, and learning utilities.
"""

__version__ = "1.0.0"
__author__ = "MailMind AI Team"
__all__ = [
    # Security & Authentication
    "SecurityUtils",
    "OAuthManager",
    "DataEncryption",
    
    # Email Processing
    "EmailParser",
    "ContentCleaner",
    "TextProcessor",
    
    # AI & ML Utilities
    "AIClient",
    "EmbeddingGenerator",
    "PromptManager",
    
    # Learning System
    "LearningTracker",
    "FeedbackProcessor",
    "KnowledgeExtractor",
    
    # Data & Storage
    "CacheManager",
    "RateLimiter",
    "BatchProcessor",
    
    # Monitoring & Analytics
    "PerformanceMonitor",
    "LearningMetrics",
    "UserBehaviorTracker",
    
    # General Utilities
    "DateUtils",
    "ValidationUtils",
    "ErrorHandler"
]

# =========================
# Import core utilities
# =========================
from .security_utils import SecurityUtils, OAuthManager, DataEncryption
from .email_utils import EmailParser, ContentCleaner, TextProcessor
from .ai_utils import AIClient, EmbeddingGenerator, PromptManager
from .learning_utils import LearningTracker, FeedbackProcessor, KnowledgeExtractor
from .storage_utils import CacheManager, RateLimiter, BatchProcessor
from .monitoring_utils import PerformanceMonitor, LearningMetrics, UserBehaviorTracker
from .general_utils import DateUtils, ValidationUtils, ErrorHandler

# =========================
# Flask Blueprint (Auth)
# =========================
from flask import Blueprint

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

# Import routes AFTER blueprint creation to avoid circular import
try:
    from . import routes  # noqa: E402,F401
except ImportError:
    import logging
    logging.warning("Auth routes not found or failed to import. Skipping route registration.")

# =========================
# Package-level Configuration
# =========================
import os
import logging
from typing import Dict, Any

# Configure package logging
logging.getLogger(__name__).addHandler(logging.NullHandler())

class PackageConfig:
    """Central configuration for utilities package"""
    
    # AI Model Configurations
    AI_MODELS = {
        "summarization": os.getenv("AI_MODEL_SUMMARY", "gpt-4"),
        "embedding": os.getenv("AI_MODEL_EMBEDDING", "text-embedding-3-small"),
        "entity_extraction": os.getenv("AI_MODEL_ENTITY", "gpt-3.5-turbo")
    }
    
    # Learning System Config
    LEARNING_CONFIG = {
        "feedback_weight": 0.8,
        "behavior_weight": 0.6,
        "decay_factor": 0.95,
        "min_confidence": 0.7,
        "batch_size": 100
    }
    
    # Performance Settings
    PERFORMANCE = {
        "cache_ttl": 3600,  # 1 hour
        "rate_limit_emails": 1000,  # per hour
        "max_batch_size": 50,
        "timeout": 30  # seconds
    }
    
    @classmethod
    def validate_config(cls) -> Dict[str, Any]:
        """Validate and return current configuration"""
        required_env_vars = [
            "OPENAI_API_KEY",
            "DATABASE_URL",
            "REDIS_URL"
        ]
        
        missing_vars = [var for var in required_env_vars if not os.getenv(var)]
        if missing_vars:
            logging.warning(f"Missing environment variables: {missing_vars}")
        
        return {
            "ai_models": cls.AI_MODELS,
            "learning_config": cls.LEARNING_CONFIG,
            "performance": cls.PERFORMANCE,
            "missing_config": missing_vars
        }

# =========================
# Initialize package configuration
# =========================
package_config = PackageConfig()

def get_package_info() -> Dict[str, Any]:
    """Get comprehensive package information"""
    return {
        "name": "gmail-ai-summarizer-utils",
        "version": __version__,
        "description": "Core utilities for self-learning Gmail AI Summarizer",
        "author": __author__,
        "modules": __all__,
        "config": package_config.validate_config()
    }

# Export package info
__package_info__ = get_package_info()

# =========================
# Initialization Logging
# =========================
_logger = logging.getLogger(__name__)
_logger.info(f"Gmail AI Summarizer Utilities v{__version__} initialized")
_logger.info(f"Available modules: {len(__all__)} utilities loaded")

# =========================
# Compatibility Check
# =========================
def check_architecture_compatibility() -> bool:
    """
    Verify compatibility with the main system architecture
    
    Returns:
        bool: True if all required components are available
    """
    required_components = [
        # Security layer
        "SecurityUtils", "OAuthManager", "DataEncryption",
        
        # Email processing
        "EmailParser", "ContentCleaner", "TextProcessor",
        
        # AI capabilities
        "AIClient", "EmbeddingGenerator", 
        
        # Learning system
        "LearningTracker", "FeedbackProcessor", "KnowledgeExtractor",
        
        # Monitoring
        "LearningMetrics", "UserBehaviorTracker"
    ]
    
    missing_components = [comp for comp in required_components if comp not in globals()]
    
    if missing_components:
        _logger.error(f"Missing required components: {missing_components}")
        return False
    
    _logger.info("All architecture components verified and compatible")
    return True

_architecture_compatible = check_architecture_compatibility()

if not _architecture_compatible:
    raise ImportError(
        "Utilities package is not fully compatible with the system architecture. "
        "Some required components are missing."
    )
