#!/usr/bin/env python3
"""
Advanced Email Marketing System for Gmail AI Summarizer
Professional automated email campaigns and user engagement
FIXED: No circular imports
"""

import os
import json
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from dataclasses import dataclass
from enum import Enum
from flask import Blueprint, render_template, request, jsonify, flash, redirect, url_for, Response
from flask_login import login_required, current_user
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text, func, and_, or_
import smtplib
# Fixed imports: preserve your usage of MimeText/MimeMultipart/MimeApplication by aliasing
from email.mime.text import MIMEText as MimeText
from email.mime.multipart import MIMEMultipart as MimeMultipart
from email.mime.application import MIMEApplication as MimeApplication
import jinja2
import redis
import time

# ✅ FIXED: Create db instance locally to avoid circular imports
db = SQLAlchemy()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create blueprint - FIXED: Use consistent name
email_marketing_bp = Blueprint('email_marketing', __name__)

# Redis connection for rate limiting and tracking
try:
    redis_client = redis.Redis(
        host=os.getenv('REDIS_HOST', 'localhost'),
        port=int(os.getenv('REDIS_PORT', 6379)),
        db=2,  # Different DB for email marketing
        decode_responses=True
    )
    redis_client.ping()
except Exception as e:
    logger.warning(f"Redis not available for email marketing: {e}")
    redis_client = None

class CampaignType(Enum):
    """Email campaign types"""
    WELCOME = "welcome"
    ONBOARDING = "onboarding"
    UPSELL = "upsell"
    ENGAGEMENT = "engagement"
    WINBACK = "winback"
    EDUCATIONAL = "educational"
    PROMOTIONAL = "promotional"

class UserSegment(Enum):
    """User segments for targeting"""
    FREE_TIER = "free_tier"
    TRIAL_USERS = "trial_users"
    ACTIVE_PAID = "active_paid"
    INACTIVE_PAID = "inactive_paid"
    POWER_USERS = "power_users"
    AT_RISK = "at_risk"
    NEW_USERS = "new_users"

@dataclass
class EmailTemplate:
    """Email template definition"""
    id: str
    name: str
    subject: str
    html_content: str
    text_content: str
    campaign_type: CampaignType
    user_segment: UserSegment
    triggers: List[str]
    is_active: bool = True
    priority: int = 1

@dataclass
class CampaignPerformance:
    """Campaign performance metrics"""
    campaign_id: str
    sent_count: int
    open_count: int
    click_count: int
    conversion_count: int
    unsubscribe_count: int
    revenue_generated: float

class AdvancedEmailMarketing:
    """
    Professional email marketing automation system
    """
    
    def __init__(self, db_session):
        self.db = db_session
        self.smtp_config = self._load_smtp_config()
        self.templates = self._load_templates()
        self.campaign_queue = []
        
    def _load_smtp_config(self) -> Dict[str, Any]:
        """Load SMTP configuration"""
        return {
            'host': os.getenv('SMTP_HOST', 'smtp.gmail.com'),
            'port': int(os.getenv('SMTP_PORT', 587)),
            'username': os.getenv('SMTP_USERNAME', ''),
            'password': os.getenv('SMTP_PASSWORD', ''),
            'use_tls': True,
            'from_email': os.getenv('FROM_EMAIL', 'noreply@aisummarizer.com'),
            'from_name': os.getenv('FROM_NAME', 'AI Summarizer')
        }
    
    def _load_templates(self) -> Dict[str, EmailTemplate]:
        """Load email templates from database"""
        try:
            templates = {}
            
            # Try to load from database first
            db_templates = None
            try:
                # Import models inside method to avoid circular imports
                from models import EmailTemplate as EmailTemplateModel
                
                if db and hasattr(EmailTemplateModel, 'query'):
                    db_templates = EmailTemplateModel.query.filter_by(is_active=True).all()
                else:
                    db_templates = None
            except ImportError as e:
                logger.debug(f"Could not import EmailTemplate model: {e}")
                db_templates = None
            except Exception as e:
                logger.debug(f"Could not load templates from database: {e}")
                db_templates = None

            if db_templates:
                for db_template in db_templates:
                    try:
                        template = EmailTemplate(
                            id=db_template.id,
                            name=db_template.name,
                            subject=db_template.subject,
                            html_content=db_template.html_content,
                            text_content=db_template.text_content,
                            campaign_type=CampaignType(db_template.campaign_type),
                            user_segment=UserSegment(db_template.user_segment),
                            triggers=json.loads(db_template.triggers) if db_template.triggers else [],
                            is_active=db_template.is_active,
                            priority=db_template.priority
                        )
                        templates[db_template.id] = template
                    except Exception as e:
                        logger.error(f"Error processing template {db_template.id}: {e}")
                        continue
                return templates
            else:
                # Create default templates
                return self._create_default_templates()
                
        except Exception as e:
            logger.error(f"Error loading email templates: {e}")
            return self._create_default_templates()
    
    def _create_default_templates(self) -> Dict[str, EmailTemplate]:
        """Create default email templates"""
        templates = {}
        
        # Welcome Email
        welcome_template = EmailTemplate(
            id="welcome_email",
            name="Welcome to AI Summarizer",
            subject="Welcome to AI Summarizer! Start Saving Time Today 🚀",
            html_content="""
            <!DOCTYPE html>
            <html>
            <head>
                <style>
                    body { font-family: Arial, sans-serif; line-height: 1.6; color: #333; }
                    .container { max-width: 600px; margin: 0 auto; padding: 20px; }
                    .header { background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 30px; text-align: center; border-radius: 10px 10px 0 0; }
                    .content { background: #f9f9f9; padding: 30px; }
                    .cta-button { display: inline-block; background: #8b5cf6; color: white; padding: 12px 30px; text-decoration: none; border-radius: 5px; font-weight: bold; }
                    .footer { background: #333; color: white; padding: 20px; text-align: center; border-radius: 0 0 10px 10px; }
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1>Welcome to AI Summarizer! 🎉</h1>
                        <p>Your journey to email productivity starts now</p>
                    </div>
                    <div class="content">
                        <h2>Hello {{user_name}}!</h2>
                        <p>Thank you for joining AI Summarizer. We're excited to help you transform how you handle email.</p>
                        
                        <h3>🚀 Get Started in 3 Easy Steps:</h3>
                        <ol>
                            <li><strong>Connect your Gmail</strong> - We securely integrate with your existing email</li>
                            <li><strong>Receive AI Summaries</strong> - Get instant summaries of your important emails</li>
                            <li><strong>Save 5+ Hours Weekly</strong> - Focus on what matters while we handle the reading</li>
                        </ol>
                        
                        <div style="text-align: center; margin: 30px 0;">
                            <a href="{{dashboard_url}}" class="cta-button">Start Using AI Summarizer</a>
                        </div>
                        
                        <h3>🎁 Special Welcome Bonus:</h3>
                        <p>As a new user, you get <strong>50 free AI summaries</strong> to experience the power of our technology.</p>
                        
                        <p>Need help? Reply to this email or visit our <a href="{{help_url}}">help center</a>.</p>
                    </div>
                    <div class="footer">
                        <p>&copy; 2024 AI Summarizer. All rights reserved.</p>
                        <p><a href="{{unsubscribe_url}}" style="color: #8b5cf6;">Unsubscribe</a> | <a href="{{preferences_url}}" style="color: #8b5cf6;">Email Preferences</a></p>
                    </div>
                </div>
            </body>
            </html>
            """,
            text_content="""
            Welcome to AI Summarizer! 🎉

            Hello {{user_name}}!

            Thank you for joining AI Summarizer. We're excited to help you transform how you handle email.

            GET STARTED IN 3 EASY STEPS:
            1. Connect your Gmail - We securely integrate with your existing email
            2. Receive AI Summaries - Get instant summaries of your important emails  
            3. Save 5+ Hours Weekly - Focus on what matters while we handle the reading

            Start Using AI Summarizer: {{dashboard_url}}

            SPECIAL WELCOME BONUS:
            As a new user, you get 50 free AI summaries to experience the power of our technology.

            Need help? Reply to this email or visit our help center: {{help_url}}

            © 2024 AI Summarizer. All rights reserved.
            Unsubscribe: {{unsubscribe_url}}
            Email Preferences: {{preferences_url}}
            """,
            campaign_type=CampaignType.WELCOME,
            user_segment=UserSegment.NEW_USERS,
            triggers=["user_signup"],
            priority=1
        )
        templates["welcome_email"] = welcome_template
        
        # Free Trial Ending
        trial_ending_template = EmailTemplate(
            id="trial_ending",
            name="Free Trial Ending Soon",
            subject="Your Free Trial Ends in 3 Days - Upgrade to Continue 🚀",
            html_content="""
            <!DOCTYPE html>
            <html>
            <head>
                <style>
                    body { font-family: Arial, sans-serif; line-height: 1.6; color: #333; }
                    .container { max-width: 600px; margin: 0 auto; padding: 20px; }
                    .header { background: linear-gradient(135deg, #f59e0b 0%, #d97706 100%); color: white; padding: 30px; text-align: center; border-radius: 10px 10px 0 0; }
                    .content { background: #f9f9f9; padding: 30px; }
                    .cta-button { display: inline-block; background: #8b5cf6; color: white; padding: 12px 30px; text-decoration: none; border-radius: 5px; font-weight: bold; }
                    .stats { background: white; padding: 20px; border-radius: 5px; margin: 20px 0; }
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1>Your Trial Ends in 3 Days! ⏰</h1>
                        <p>Upgrade to keep your AI email assistant</p>
                    </div>
                    <div class="content">
                        <h2>Hello {{user_name}},</h2>
                        <p>Your free trial of AI Summarizer ends in <strong>3 days</strong>. Don't lose access to the features you've been enjoying!</p>
                        
                        <div class="stats">
                            <h3>📊 Your Trial Usage:</h3>
                            <p>• {{summary_count}} AI summaries generated</p>
                            <p>• {{time_saved}} hours estimated time saved</p>
                            <p>• {{emails_processed}} emails processed</p>
                        </div>
                        
                        <h3>🎁 Special Upgrade Offer:</h3>
                        <p>Upgrade now and get <strong>20% off your first 3 months</strong> of any paid plan!</p>
                        
                        <div style="text-align: center; margin: 30px 0;">
                            <a href="{{upgrade_url}}" class="cta-button">Upgrade Now & Save 20%</a>
                        </div>
                        
                        <p><strong>Popular Features You'll Keep:</strong></p>
                        <ul>
                            <li>✅ Unlimited AI summaries</li>
                            <li>✅ Priority processing</li>
                            <li>✅ Advanced analytics</li>
                            <li>✅ Team collaboration</li>
                        </ul>
                        
                        <p>Questions? Reply to this email - we're happy to help!</p>
                    </div>
                </div>
            </body>
            </html>
            """,
            text_content="""
            Your Trial Ends in 3 Days! ⏰

            Hello {{user_name}},

            Your free trial of AI Summarizer ends in 3 days. Don't lose access to the features you've been enjoying!

            YOUR TRIAL USAGE:
            • {{summary_count}} AI summaries generated
            • {{time_saved}} hours estimated time saved  
            • {{emails_processed}} emails processed

            SPECIAL UPGRADE OFFER:
            Upgrade now and get 20% off your first 3 months of any paid plan!

            Upgrade Now: {{upgrade_url}}

            POPULAR FEATURES YOU'LL KEEP:
            ✅ Unlimited AI summaries
            ✅ Priority processing  
            ✅ Advanced analytics
            ✅ Team collaboration

            Questions? Reply to this email - we're happy to help!
            """,
            campaign_type=CampaignType.UPSELL,
            user_segment=UserSegment.TRIAL_USERS,
            triggers=["trial_ending_3_days"],
            priority=1
        )
        templates["trial_ending"] = trial_ending_template
        
        # Inactive User Winback
        winback_template = EmailTemplate(
            id="winback_inactive",
            name="We Miss You - Come Back to AI Summarizer",
            subject="We've missed you! 🎁 Special offer inside...",
            html_content="""
            <!DOCTYPE html>
            <html>
            <head>
                <style>
                    body { font-family: Arial, sans-serif; line-height: 1.6; color: #333; }
                    .container { max-width: 600px; margin: 0 auto; padding: 20px; }
                    .header { background: linear-gradient(135deg, #ec4899 0%, #8b5cf6 100%); color: white; padding: 30px; text-align: center; border-radius: 10px 10px 0 0; }
                    .content { background: #f9f9f9; padding: 30px; }
                    .cta-button { display: inline-block; background: #8b5cf6; color: white; padding: 12px 30px; text-decoration: none; border-radius: 5px; font-weight: bold; }
                    .offer { background: white; padding: 20px; border: 2px dashed #8b5cf6; border-radius: 5px; margin: 20px 0; text-align: center; }
                </style>
            </head>
            <body>
                <div class="container">
                    <div class="header">
                        <h1>We've Missed You! 💫</h1>
                        <p>Come back to AI Summarizer</p>
                    </div>
                    <div class="content">
                        <h2>Hello {{user_name}},</h2>
                        <p>We noticed you haven't been using AI Summarizer lately. We hope everything is okay!</p>
                        
                        <p>Since you've been away, we've added some exciting new features:</p>
                        <ul>
                            <li>🚀 <strong>Faster AI Processing</strong> - Summaries in seconds</li>
                            <li>📊 <strong>Enhanced Analytics</strong> - Deeper insights into your email habits</li>
                            <li>🔒 <strong>Improved Security</strong> - Better protection for your data</li>
                            <li>🎯 <strong>Smarter Summaries</strong> - More accurate and actionable insights</li>
                        </ul>
                        
                        <div class="offer">
                            <h3>🎁 Special Welcome Back Offer!</h3>
                            <p>Use code <strong>WELCOMEBACK25</strong> for <strong>25% off</strong> any plan for 6 months!</p>
                            <p style="font-size: 0.9em; color: #666;">Offer valid for 7 days</p>
                        </div>
                        
                        <div style="text-align: center; margin: 30px 0;">
                            <a href="{{dashboard_url}}" class="cta-button">Come Back & Save 25%</a>
                        </div>
                        
                        <p>Have questions or feedback? We'd love to hear from you! Reply to this email anytime.</p>
                    </div>
                </div>
            </body>
            </html>
            """,
            text_content="""
            We've Missed You! 💫

            Hello {{user_name}},

            We noticed you haven't been using AI Summarizer lately. We hope everything is okay!

            Since you've been away, we've added some exciting new features:
            🚀 Faster AI Processing - Summaries in seconds
            📊 Enhanced Analytics - Deeper insights into your email habits  
            🔒 Improved Security - Better protection for your data
            🎯 Smarter Summaries - More accurate and actionable insights

            SPECIAL WELCOME BACK OFFER!
            Use code WELCOMEBACK25 for 25% off any plan for 6 months!
            Offer valid for 7 days

            Come Back & Save 25%: {{dashboard_url}}

            Have questions or feedback? We'd love to hear from you! Reply to this email anytime.
            """,
            campaign_type=CampaignType.WINBACK,
            user_segment=UserSegment.AT_RISK,
            triggers=["inactive_30_days"],
            priority=2
        )
        templates["winback_inactive"] = winback_template
        
        # Save templates to database
        self._save_templates_to_db(templates)
        
        return templates
    
    def _save_templates_to_db(self, templates: Dict[str, EmailTemplate]):
        """Save email templates to database"""
        try:
            for template_id, template in templates.items():
                db_template = None
                try:
                    # Import models inside method to avoid circular imports
                    from models import EmailTemplate as EmailTemplateModel
                    
                    if db and hasattr(EmailTemplateModel, 'query'):
                        db_template = EmailTemplateModel.query.filter_by(id=template_id).first()
                except Exception as e:
                    logger.debug(f"Could not query template {template_id}: {e}")
                    db_template = None

                if not db_template:
                    try:
                        # Create new template in database
                        db_template = EmailTemplateModel(
                            id=template_id,
                            name=template.name,
                            subject=template.subject,
                            html_content=template.html_content,
                            text_content=template.text_content,
                            campaign_type=template.campaign_type.value,
                            user_segment=template.user_segment.value,
                            triggers=json.dumps(template.triggers),
                            is_active=template.is_active,
                            priority=template.priority
                        )
                        if self.db:
                            self.db.session.add(db_template)
                    except Exception as e:
                        logger.error(f"Error creating template {template_id} in database: {e}")
                        continue
            
            if self.db:
                self.db.session.commit()
            logger.info("Email templates saved to database")
            
        except Exception as e:
            logger.error(f"Error saving templates to database: {e}")
            if self.db:
                try:
                    self.db.session.rollback()
                except Exception:
                    pass
    
    def send_email(self, to_email: str, template_id: str, template_vars: Dict[str, Any]) -> bool:
        """Send an email using a template"""
        try:
            template = self.templates.get(template_id)
            if not template or not template.is_active:
                logger.error(f"Template {template_id} not found or inactive")
                return False
            
            # Check rate limiting
            if not self._check_rate_limit(to_email):
                logger.warning(f"Rate limit exceeded for {to_email}")
                return False
            
            # Render template with variables
            html_content = self._render_template(template.html_content, template_vars)
            text_content = self._render_template(template.text_content, template_vars)
            
            # Create email message
            msg = MimeMultipart('alternative')
            msg['Subject'] = template.subject
            msg['From'] = f"{self.smtp_config['from_name']} <{self.smtp_config['from_email']}>"
            msg['To'] = to_email
            msg['Reply-To'] = self.smtp_config['from_email']
            
            # Add text and HTML parts
            msg.attach(MimeText(text_content, 'plain'))
            msg.attach(MimeText(html_content, 'html'))
            
            # Send email - FIXED: Safe SMTP connection
            try:
                with smtplib.SMTP(self.smtp_config['host'], self.smtp_config['port']) as server:
                    if self.smtp_config['use_tls']:
                        server.starttls()
                    # Only attempt login if credentials provided
                    if self.smtp_config.get('username') and self.smtp_config.get('password'):
                        server.login(self.smtp_config['username'], self.smtp_config['password'])
                    server.send_message(msg)
            except Exception as smtp_error:
                logger.error(f"SMTP error sending email to {to_email}: {smtp_error}")
                return False
            
            # Track email sent
            self._track_email_sent(to_email, template_id, template_vars)
            
            logger.info(f"Email sent to {to_email} using template {template_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error sending email to {to_email}: {e}")
            return False
    
    def _render_template(self, template: str, variables: Dict[str, Any]) -> str:
        """Render template with variables"""
        try:
            env = jinja2.Environment()
            template_obj = env.from_string(template)
            return template_obj.render(**variables)
        except Exception as e:
            logger.error(f"Error rendering template: {e}")
            return template
    
    def _check_rate_limit(self, email: str) -> bool:
        """Check if email is within rate limits"""
        if not redis_client:
            return True
        
        key = f"email_rate_limit:{email}"
        current = redis_client.get(key)
        
        if current and int(current) >= 10:  # Max 10 emails per hour
            return False
        
        # Increment counter
        if current:
            redis_client.incr(key)
        else:
            redis_client.setex(key, 3600, 1)  # 1 hour expiry
        
        return True
    
    def _track_email_sent(self, email: str, template_id: str, variables: Dict[str, Any]):
        """Track email sent for analytics"""
        try:
            # Import models inside method to avoid circular imports
            from models import EmailCampaign
            
            if self.db and hasattr(EmailCampaign, 'query'):
                campaign = EmailCampaign(
                    template_id=template_id,
                    user_email=email,
                    sent_at=datetime.utcnow(),
                    variables=json.dumps(variables),
                    status='sent'
                )
                self.db.session.add(campaign)
                self.db.session.commit()
            
            # Track in Redis for real-time analytics
            if redis_client:
                redis_client.incr(f"campaign:{template_id}:sent")
            
        except Exception as e:
            logger.error(f"Error tracking email: {e}")
            if self.db:
                try:
                    self.db.session.rollback()
                except Exception:
                    pass
    
    def track_email_open(self, campaign_id: str, user_email: str):
        """Track email open"""
        try:
            # Import models inside method to avoid circular imports
            from models import EmailCampaign
            
            if db and hasattr(EmailCampaign, 'query'):
                campaign = EmailCampaign.query.get(campaign_id)
                if campaign:
                    campaign.opened_at = datetime.utcnow()
                    campaign.status = 'opened'
                    db.session.commit()
                    
                    if redis_client:
                        redis_client.incr(f"campaign:{campaign.template_id}:opened")
                    
                    logger.info(f"Email opened: {user_email}")
        except Exception as e:
            logger.error(f"Error tracking email open: {e}")
    
    def track_email_click(self, campaign_id: str, user_email: str, click_url: str):
        """Track email click"""
        try:
            # Import models inside method to avoid circular imports
            from models import EmailCampaign
            
            if db and hasattr(EmailCampaign, 'query'):
                campaign = EmailCampaign.query.get(campaign_id)
                if campaign:
                    campaign.clicked_at = datetime.utcnow()
                    campaign.click_url = click_url
                    campaign.status = 'clicked'
                    db.session.commit()
                    
                    if redis_client:
                        redis_client.incr(f"campaign:{campaign.template_id}:clicked")
                    
                    logger.info(f"Email clicked: {user_email} -> {click_url}")
        except Exception as e:
            logger.error(f"Error tracking email click: {e}")
    
    def get_users_for_segment(self, segment: UserSegment, limit: int = 1000) -> List[Dict[str, Any]]:
        """Get users for a specific segment"""
        try:
            # Import models inside method to avoid circular imports
            from models import User, Subscription
            
            users = []
            
            if segment == UserSegment.NEW_USERS:
                # Users who signed up in last 7 days
                cutoff_date = datetime.utcnow() - timedelta(days=7)
                users = User.query.filter(
                    User.created_at >= cutoff_date
                ).limit(limit).all()
            
            elif segment == UserSegment.TRIAL_USERS:
                # Users with active trials - FIXED: Use string comparison for status
                users = User.query.join(Subscription).filter(
                    Subscription.status == 'trial'  # FIXED: Use string value
                ).limit(limit).all()
            
            elif segment == UserSegment.AT_RISK:
                # Users inactive for 30+ days - FIXED: Use last_login instead of last_active
                cutoff_date = datetime.utcnow() - timedelta(days=30)
                users = User.query.filter(
                    User.last_login <= cutoff_date
                ).limit(limit).all()
            
            elif segment == UserSegment.FREE_TIER:
                # Free tier users with some activity
                cutoff_date = datetime.utcnow() - timedelta(days=7)
                users = User.query.filter(
                    User.last_login >= cutoff_date
                ).limit(limit).all()
            
            else:
                users = []
            
            return [{
                'id': user.id,
                'email': user.email,
                'name': getattr(user, 'name', user.email.split('@')[0]),  # FIXED: Safe name extraction
                'created_at': user.created_at,
                'last_active': getattr(user, 'last_login', user.created_at)  # FIXED: Use last_login
            } for user in users]
            
        except Exception as e:
            logger.error(f"Error getting users for segment {segment}: {e}")
            return []
    
    def run_campaign(self, template_id: str, segment: UserSegment, batch_size: int = 100) -> Dict[str, Any]:
        """Run an email campaign for a segment"""
        try:
            template = self.templates.get(template_id)
            if not template:
                return {'success': False, 'message': 'Template not found'}
            
            users = self.get_users_for_segment(segment, batch_size)
            sent_count = 0
            error_count = 0
            
            for user in users:
                template_vars = self._get_template_variables(user, template)
                
                if self.send_email(user['email'], template_id, template_vars):
                    sent_count += 1
                else:
                    error_count += 1
                
                # Small delay to avoid rate limiting
                time.sleep(0.1)
            
            return {
                'success': True,
                'sent_count': sent_count,
                'error_count': error_count,
                'total_users': len(users)
            }
            
        except Exception as e:
            logger.error(f"Error running campaign {template_id}: {e}")
            return {'success': False, 'message': str(e)}
    
    def _get_template_variables(self, user: Dict[str, Any], template: EmailTemplate) -> Dict[str, Any]:
        """Get template variables for a user"""
        base_url = os.getenv('APP_URL', 'http://localhost:5000')  # FIXED: Default to localhost
        
        variables = {
            'user_name': user['name'],
            'user_email': user['email'],
            'dashboard_url': f"{base_url}/dashboard",
            'upgrade_url': f"{base_url}/upgrade",
            'help_url': f"{base_url}/help",
            'unsubscribe_url': f"{base_url}/unsubscribe?email={user['email']}",
            'preferences_url': f"{base_url}/email-preferences",
            'current_date': datetime.utcnow().strftime('%B %d, %Y')
        }
        
        # Add campaign-specific variables
        if template.campaign_type == CampaignType.UPSELL:
            variables.update({
                'summary_count': 25,  # Would come from user data
                'time_saved': 12,
                'emails_processed': 150
            })
        
        return variables
    
    def get_campaign_performance(self, template_id: str, days: int = 30) -> CampaignPerformance:
        """Get campaign performance metrics"""
        try:
            start_date = datetime.utcnow() - timedelta(days=days)
            
            stats = None
            # Import models inside method to avoid circular imports
            from models import EmailCampaign
            
            if db and hasattr(EmailCampaign, 'query'):
                stats = db.session.query(
                    func.count(EmailCampaign.id).label('sent'),
                    func.count(EmailCampaign.opened_at).label('opened'),
                    func.count(EmailCampaign.clicked_at).label('clicked')
                ).filter(
                    EmailCampaign.template_id == template_id,
                    EmailCampaign.sent_at >= start_date
                ).first()
            
            # This would include conversion tracking from your analytics
            conversion_count = 0
            revenue_generated = 0.0
            unsubscribe_count = 0
            
            sent_count = (stats.sent if stats else 0) or 0
            open_count = (stats.opened if stats else 0) or 0
            click_count = (stats.clicked if stats else 0) or 0
            
            return CampaignPerformance(
                campaign_id=template_id,
                sent_count=sent_count,
                open_count=open_count,
                click_count=click_count,
                conversion_count=conversion_count,
                unsubscribe_count=unsubscribe_count,
                revenue_generated=revenue_generated
            )
            
        except Exception as e:
            logger.error(f"Error getting campaign performance: {e}")
            return CampaignPerformance(template_id, 0, 0, 0, 0, 0, 0.0)
    
    def get_overall_performance(self, days: int = 30) -> Dict[str, Any]:
        """Get overall email marketing performance"""
        try:
            start_date = datetime.utcnow() - timedelta(days=days)
            
            total_stats = None
            # Import models inside method to avoid circular imports
            from models import EmailCampaign
            
            if db and hasattr(EmailCampaign, 'query'):
                total_stats = db.session.query(
                    func.count(EmailCampaign.id).label('total_sent'),
                    func.count(EmailCampaign.opened_at).label('total_opened'),
                    func.count(EmailCampaign.clicked_at).label('total_clicked')
                ).filter(
                    EmailCampaign.sent_at >= start_date
                ).first()
            
            total_sent = (total_stats.total_sent if total_stats else 0) or 0
            total_opened = (total_stats.total_opened if total_stats else 0) or 0
            total_clicked = (total_stats.total_clicked if total_stats else 0) or 0
            
            open_rate = (total_opened / total_sent * 100) if total_sent > 0 else 0
            click_rate = (total_clicked / total_sent * 100) if total_sent > 0 else 0
            click_to_open_rate = (total_clicked / total_opened * 100) if total_opened > 0 else 0
            
            return {
                'total_sent': total_sent,
                'total_opened': total_opened,
                'total_clicked': total_clicked,
                'open_rate': round(open_rate, 2),
                'click_rate': round(click_rate, 2),
                'click_to_open_rate': round(click_to_open_rate, 2),
                'time_period': f'last_{days}_days'
            }
            
        except Exception as e:
            logger.error(f"Error getting overall performance: {e}")
            return {}

# Global email marketing instance
email_marketing = None

def get_email_marketing():
    """Get or create email marketing instance"""
    global email_marketing
    if email_marketing is None and db:
        email_marketing = AdvancedEmailMarketing(db)
    return email_marketing

# =======================
# EMAIL MARKETING ROUTES
# =======================

@email_marketing_bp.route('/dashboard')
@login_required
def marketing_dashboard():
    """Email marketing dashboard"""
    if not current_user.is_admin:
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    email_marketing = get_email_marketing()
    if not email_marketing:
        flash('Email marketing system not available', 'error')
        return redirect(url_for('dashboard'))
    
    performance = email_marketing.get_overall_performance(30)
    
    # Get performance for each template
    template_performance = {}
    for template_id in email_marketing.templates.keys():
        template_performance[template_id] = email_marketing.get_campaign_performance(template_id, 30)
    
    return render_template('email_marketing/dashboard.html',
                         performance=performance,
                         template_performance=template_performance,
                         templates=email_marketing.templates,
                         current_user=current_user)

@email_marketing_bp.route('/campaigns')
@login_required
def manage_campaigns():
    """Manage email campaigns"""
    if not current_user.is_admin:
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    email_marketing = get_email_marketing()
    if not email_marketing:
        flash('Email marketing system not available', 'error')
        return redirect(url_for('dashboard'))
    
    return render_template('email_marketing/campaigns.html',
                         templates=email_marketing.templates,
                         current_user=current_user)

@email_marketing_bp.route('/api/run-campaign', methods=['POST'])
@login_required
def api_run_campaign():
    """API endpoint to run an email campaign"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    try:
        data = request.get_json()
        template_id = data.get('template_id')
        segment_str = data.get('segment')
        batch_size = data.get('batch_size', 100)
        
        if not template_id or not segment_str:
            return jsonify({'success': False, 'message': 'Missing required parameters'}), 400
        
        # Convert string to UserSegment enum
        try:
            segment = UserSegment(segment_str)
        except ValueError:
            return jsonify({'success': False, 'message': f'Invalid segment: {segment_str}'}), 400
        
        email_marketing = get_email_marketing()
        if not email_marketing:
            return jsonify({'success': False, 'message': 'Email marketing system not available'}), 500
            
        result = email_marketing.run_campaign(template_id, segment, batch_size)
        
        return jsonify(result)
        
    except Exception as e:
        logger.error(f"Run campaign API error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@email_marketing_bp.route('/api/campaign-performance/<template_id>')
@login_required
def api_campaign_performance(template_id):
    """API endpoint for campaign performance"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    try:
        days = request.args.get('days', 30, type=int)
        email_marketing = get_email_marketing()
        if not email_marketing:
            return jsonify({'success': False, 'message': 'Email marketing system not available'}), 500
            
        performance = email_marketing.get_campaign_performance(template_id, days)
        
        return jsonify({
            'success': True,
            'performance': {
                'sent_count': performance.sent_count,
                'open_count': performance.open_count,
                'click_count': performance.click_count,
                'conversion_count': performance.conversion_count,
                'unsubscribe_count': performance.unsubscribe_count,
                'revenue_generated': performance.revenue_generated,
                'open_rate': (performance.open_count / performance.sent_count * 100) if performance.sent_count > 0 else 0,
                'click_rate': (performance.click_count / performance.sent_count * 100) if performance.sent_count > 0 else 0
            }
        })
    except Exception as e:
        logger.error(f"Campaign performance API error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@email_marketing_bp.route('/api/overall-performance')
@login_required
def api_overall_performance():
    """API endpoint for overall performance"""
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    try:
        days = request.args.get('days', 30, type=int)
        email_marketing = get_email_marketing()
        if not email_marketing:
            return jsonify({'success': False, 'message': 'Email marketing system not available'}), 500
            
        performance = email_marketing.get_overall_performance(days)
        
        return jsonify({
            'success': True,
            'performance': performance
        })
    except Exception as e:
        logger.error(f"Overall performance API error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@email_marketing_bp.route('/track/open/<campaign_id>')
def track_email_open_route(campaign_id):
    """Track email opens (pixel tracking)"""
    try:
        email_marketing = get_email_marketing()
        if email_marketing:
            email_marketing.track_email_open(campaign_id, 'unknown')  # Email would come from tracking params
        
        # Return transparent 1x1 pixel
        pixel = b'\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\x00\x00\x00\x21\xf9\x04\x01\x00\x00\x00\x00\x2c\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02\x44\x01\x00\x3b'
        return Response(pixel, mimetype='image/gif')
        
    except Exception as e:
        logger.error(f"Track open error: {e}")
        return '', 200

@email_marketing_bp.route('/track/click/<campaign_id>')
def track_email_click_route(campaign_id):
    """Track email clicks"""
    try:
        redirect_url = request.args.get('url', '/')
        user_email = request.args.get('email', 'unknown')
        
        email_marketing = get_email_marketing()
        if email_marketing:
            email_marketing.track_email_click(campaign_id, user_email, redirect_url)
        
        return redirect(redirect_url)
        
    except Exception as e:
        logger.error(f"Track click error: {e}")
        return redirect('/')

# =======================
# AUTOMATION TRIGGERS
# =======================

def trigger_welcome_email(user_id: int):
    """Trigger welcome email for new user"""
    try:
        if not db:
            return False
            
        # Import models inside function to avoid circular imports
        from models import User
        
        user = User.query.get(user_id)
        if not user:
            return False
        
        email_marketing = get_email_marketing()
        if not email_marketing:
            return False
            
        template_vars = email_marketing._get_template_variables(
            {'id': user.id, 'email': user.email, 'name': getattr(user, 'name', user.email.split('@')[0])},
            email_marketing.templates['welcome_email']
        )
        
        return email_marketing.send_email(user.email, 'welcome_email', template_vars)
        
    except Exception as e:
        logger.error(f"Error triggering welcome email: {e}")
        return False

def trigger_trial_ending_emails():
    """Trigger trial ending emails for users with expiring trials"""
    try:
        email_marketing = get_email_marketing()
        if not email_marketing:
            return False
            
        result = email_marketing.run_campaign('trial_ending', UserSegment.TRIAL_USERS, 500)
        return result['success']
        
    except Exception as e:
        logger.error(f"Error triggering trial ending emails: {e}")
        return False

def trigger_winback_emails():
    """Trigger winback emails for inactive users"""
    try:
        email_marketing = get_email_marketing()
        if not email_marketing:
            return False
            
        result = email_marketing.run_campaign('winback_inactive', UserSegment.AT_RISK, 500)
        return result['success']
        
    except Exception as e:
        logger.error(f"Error triggering winback emails: {e}")
        return False

# =======================
# INITIALIZATION
# =======================

def initialize_email_marketing(app):
    """Initialize email marketing system with Flask app"""
    global email_marketing
    
    try:
        with app.app_context():
            email_marketing = AdvancedEmailMarketing(db)
            app.logger.info("Advanced email marketing system initialized successfully")
    except Exception as e:
        app.logger.error(f"Failed to initialize email marketing: {e}")

# Export the blueprint
def get_email_marketing_blueprint():
    """Get the email marketing blueprint for registration"""
    return email_marketing_bp

if __name__ == "__main__":
    print(" Advanced Email Marketing System")
    print("=" * 50)
    print("Features:")
    print(" Automated Email Campaigns")
    print(" User Segmentation & Targeting")
    print(" Professional Email Templates")
    print(" Real-time Performance Tracking")
    print(" Rate Limiting & Delivery Optimization")
    print(" Open & Click Tracking")
    print(" Conversion Analytics")
    print(" SMTP Integration")
    print("\n Ready to convert users and drive revenue!")