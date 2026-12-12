#!/usr/bin/env python3
"""
Gmail AI Summarizer - Main Application
DEBUGGED & COMPATIBLE VERSION - Fixed registration and login issues
"""
from dotenv import load_dotenv
import os
import sys
import logging
import re

# Ensure UTF-8 output for Windows console
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')
from datetime import datetime
from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from flask_caching import Cache
from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, validators
from werkzeug.security import generate_password_hash, check_password_hash
import uuid

load_dotenv()

# Import from your existing structure
from config import current_config, is_feature_enabled, get_subscription_plan

#  FIXED: Create SQLAlchemy instance globally (same as in models.py)
db = SQLAlchemy()
login_manager = LoginManager()
cache = Cache()
csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address)
migrate = Migrate()

# Form classes
class LoginForm(FlaskForm):
    email = StringField('Email', [validators.DataRequired(), validators.Email()])
    password = PasswordField('Password', [validators.DataRequired()])
    remember = BooleanField('Remember Me')

class RegistrationForm(FlaskForm):
    name = StringField('Name', [
        validators.DataRequired(), 
        validators.Length(min=2, max=100)
    ])
    email = StringField('Email', [
        validators.DataRequired(), 
        validators.Email()
    ])
    password = PasswordField('Password', [
        validators.DataRequired(),
        validators.Length(min=8, message="Password must be at least 8 characters")
    ])
    confirm_password = PasswordField('Confirm Password', [
        validators.DataRequired(),
        validators.EqualTo('password', message="Passwords must match")
    ])
    terms = BooleanField('I agree to the terms and conditions', [
        validators.DataRequired(message="You must agree to the terms and conditions")
    ])
    newsletter = BooleanField('Send me product updates and tips')

class ForgotPasswordForm(FlaskForm):
    email = StringField('Email', [validators.DataRequired(), validators.Email()])

class RegistrationValidator:
    """Professional validation class for user registration"""
    
    @staticmethod
    def validate_email_format(email):
        pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        if not re.match(pattern, email):
            return False, "Please enter a valid email address"
        
        disposable_domains = [
            'tempmail.com', 'throwaway.com', 'fake.com', 'guerrillamail.com',
            'mailinator.com', '10minutemail.com', 'yopmail.com'
        ]
        domain = email.split('@')[1].lower()
        if domain in disposable_domains:
            return False, "Disposable email addresses are not allowed"
            
        return True, "Email is valid"
    
    @staticmethod
    def validate_password_strength(password):
        if len(password) < 8:
            return False, "Password must be at least 8 characters"
        
        checks = {
            'uppercase': bool(re.search(r'[A-Z]', password)),
            'lowercase': bool(re.search(r'[a-z]', password)),
            'digit': bool(re.search(r'\d', password)),
            'special': bool(re.search(r'[@$!%*?&]', password))
        }
        
        missing = [key for key, value in checks.items() if not value]
        if missing:
            return False, f"Password missing: {', '.join(missing)}"
        
        return True, "Password is strong"
    
    @staticmethod
    def validate_name(name):
        if not name or not name.strip():
            return False, "Name cannot be empty"
        if len(name.strip()) < 2:
            return False, "Name must be at least 2 characters"
        if len(name.strip()) > 100:
            return False, "Name must be less than 100 characters"
        if re.search(r'[0-9@#$%^&*()_+={}\[\]:;"\'|\\<>,.?/~`]', name):
            return False, "Name contains invalid characters"
        return True, "Name is valid"

def create_app():
    """Application factory"""
    app = Flask(__name__)
    
    # Load configuration
    app.config.from_object(current_config)
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///app.db'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
    
    #  FIXED: Initialize extensions with app
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    cache.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)
    
    # Configure login manager
    login_manager.login_view = 'login'
    login_manager.login_message = 'Please log in to access this page.'
    
    setup_logging(app)
    register_blueprints(app)
    register_error_handlers(app)
    register_context_processors(app)
    register_request_handlers(app)
    setup_user_loader()
    register_routes(app)
    
    return app

def setup_logging(app):
    """Configure logging"""
    if not os.path.exists('logs'):
        os.mkdir('logs')
    
    logging.basicConfig(
        level=getattr(logging, app.config.get('LOG_LEVEL', 'INFO')),
        format='%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]',
        handlers=[
            logging.FileHandler('logs/app.log'),
            logging.StreamHandler()
        ]
    )
    app.logger.info('Gmail AI Summarizer starting...')

def register_blueprints(app):
    """Register blueprints"""
    try:
        from auth.routes import auth_bp
        app.register_blueprint(auth_bp, url_prefix='/auth')
        app.logger.info(' Auth blueprint registered')
    except ImportError as e:
        app.logger.warning(f'Auth blueprint not found: {e}')
        from flask import Blueprint
        auth_bp = Blueprint('auth', __name__)
        app.register_blueprint(auth_bp, url_prefix='/auth')
    
    try:
        from auth.register import get_blueprint as get_register_bp
        register_bp = get_register_bp()
        app.register_blueprint(register_bp, url_prefix='/auth')
        app.logger.info(' Registration blueprint registered')
    except ImportError as e:
        app.logger.warning(f'Registration module not found: {e}')
        from flask import Blueprint
        register_bp = Blueprint('register', __name__)
        app.register_blueprint(register_bp, url_prefix='/auth')
    
    # Other blueprints
    blueprints = [
        ('monetization', 'monetization_bp', '/monetization'),
        ('insights', 'insights_bp', '/insights'),
        ('admin_controls', 'admin_bp', '/admin'),
        ('analytics', 'analytics_bp', '/analytics'),
        ('email_marketing', 'email_marketing_bp', '/email-marketing'),
        ('pricing', 'pricing_bp', '/pricing')
    ]
    
    for module_name, bp_name, url_prefix in blueprints:
        try:
            module = __import__(module_name)
            bp = getattr(module, bp_name)
            app.register_blueprint(bp, url_prefix=url_prefix)
            app.logger.info(f' {module_name} blueprint registered')
        except ImportError as e:
            app.logger.warning(f'{module_name} blueprint not found: {e}')

def register_error_handlers(app):
    """Error handlers"""
    @app.errorhandler(404)
    def not_found_error(error):
        app.logger.warning(f'404: {request.url}')
        if request.headers.get('Content-Type') == 'application/json':
            return jsonify({'error': 'Resource not found'}), 404
        return render_template('404.html'), 404
    
    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        app.logger.error(f'500: {error}')
        if request.headers.get('Content-Type') == 'application/json':
            return jsonify({'error': 'Internal server error'}), 500
        return render_template('500.html'), 500
    
    @app.errorhandler(429)
    def ratelimit_error(error):
        return jsonify({'error': 'Rate limit exceeded', 'retry_after': error.description}), 429

def register_context_processors(app):
    """Context processors"""
    @app.context_processor
    def inject_global_variables():
        return dict(
            app_name=current_config.APP_NAME,
            current_year=datetime.now().year,
            is_feature_enabled=is_feature_enabled,
            company_name=getattr(current_config, 'COMPANY_NAME', 'AI Summarizer'),
            enable_subscriptions=is_feature_enabled('subscriptions'),
            enable_ads=is_feature_enabled('ads'),
            enable_personalization=is_feature_enabled('personalization'),
            enable_insights=is_feature_enabled('insights')
        )
    
    @app.context_processor
    def inject_url_helpers():
        def get_auth_url(endpoint):
            url_map = {
                'auth.forgot_password': 'forgot_password',
                'auth.login': 'login', 
                'auth.signup': 'signup',
                'auth.register': 'show_registration_form',
                'register.handle_registration': 'handle_registration',
                'register.terms_and_conditions': 'terms_and_conditions',
                'register.privacy_policy': 'privacy_policy',
                'register.show_registration_form': 'show_registration_form',
                'register': 'handle_registration'
            }
            return url_for(url_map.get(endpoint, endpoint))
        return dict(get_auth_url=get_auth_url)

def register_request_handlers(app):
    """Request handlers"""
    @app.before_request
    def before_request():
        session.permanent = True
        
        if current_user.is_authenticated:
            try:
                from personalization import create_personalization_engine
                personalization_engine = create_personalization_engine(db.session)
                session['personalization_engine'] = personalization_engine
            except Exception as e:
                app.logger.debug(f"Personalization init: {e}")
    
    @app.after_request
    def after_request(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        return response

def setup_user_loader():
    """User loader for Flask-Login"""
    @login_manager.user_loader
    def load_user(user_id):
        try:
            from models import User
            return User.query.get(user_id)
        except Exception as e:
            logging.error(f"User loader error: {e}")
            return None

def register_routes(app):
    """All application routes"""
    
    # =======================
    # AUTHENTICATION ROUTES - FIXED
    # =======================
    
    @app.route('/login', methods=['GET', 'POST'])
    def login():
        """Login page - FIXED"""
        if current_user.is_authenticated:
            return redirect(url_for('dashboard'))
        
        form = LoginForm()
        if form.validate_on_submit():
            try:
                from models import User
                user = User.query.filter_by(email=form.email.data).first()
                
                if user and user.check_password(form.password.data):
                    login_user(user, remember=form.remember.data)
                    flash('Logged in successfully!', 'success')
                    return redirect(url_for('dashboard'))
                else:
                    flash('Invalid email or password', 'error')
            except Exception as e:
                app.logger.error(f"Login error: {e}")
                flash('An error occurred during login', 'error')
        
        return render_template('auth/login.html', form=form)

    @app.route('/register', methods=['GET', 'POST'])
    def register():
        """Registration page - FIXED & WORKING"""
        if current_user.is_authenticated:
            flash('You are already logged in.', 'info')
            return redirect(url_for('dashboard'))
        
        form = RegistrationForm()
        
        if form.validate_on_submit():
            try:
                from models import User, Subscription
                
                # Check if user already exists
                existing_user = User.query.filter_by(email=form.email.data).first()
                if existing_user:
                    flash('An account with this email already exists', 'error')
                    return redirect(url_for('register'))
                
                #  FIXED: Use User model's set_password method
                new_user = User(
                    id=str(uuid.uuid4()),
                    email=form.email.data.lower(),
                    name=form.name.data,
                    created_at=datetime.utcnow(),
                    last_login=datetime.utcnow(),
                    newsletter_opt_in=bool(form.newsletter.data)
                )
                new_user.set_password(form.password.data)  #  This now works!
                
                db.session.add(new_user)
                db.session.commit()
                
                app.logger.info(f"User created successfully: {form.email.data}")
                
                # Create free subscription
                free_subscription = Subscription(
                    user_id=new_user.id,
                    tier='free',
                    status='active',
                    start_date=datetime.utcnow(),
                    features={
                        'ai_summaries': 50,
                        'email_processing': 100,
                        'basic_insights': True
                    }
                )
                db.session.add(free_subscription)
                db.session.commit()
                
                # Log the user in
                login_user(new_user)
                flash(f'Account created successfully! Welcome to {current_config.APP_NAME}', 'success')
                return redirect(url_for('dashboard'))
                
            except Exception as e:
                db.session.rollback()
                app.logger.error(f'Registration error: {str(e)}')
                app.logger.error(f'Error details: {type(e).__name__}')
                flash('An error occurred during registration. Please try again.', 'error')
        
        return render_template('auth/register.html', form=form)

    @app.route('/logout')
    @login_required
    def logout():
        """Handle logout"""
        logout_user()
        flash('You have been logged out.', 'success')
        return redirect(url_for('index'))
    
    # =======================
    # PUBLIC ROUTES
    # =======================
    
    @app.route('/')
    @cache.cached(timeout=300)
    def index():
        return render_template('index.html')
    
    @app.route('/features')
    @cache.cached(timeout=600)
    def features():
        return render_template('features.html')
    
    @app.route('/about')
    def about():
        return render_template('about.html')
    
    @app.route('/pricing')
    @cache.cached(timeout=3600)
    def pricing():
        if not is_feature_enabled('subscriptions'):
            return redirect(url_for('index'))
        return render_template('pricing.html', plans=get_subscription_plan('all'))
    
    @app.route('/terms')
    def terms_and_conditions():
        return render_template('legal/terms.html')
    
    @app.route('/privacy')
    def privacy_policy():
        return render_template('legal/privacy.html')
    
    # =======================
    # VALIDATION ROUTES
    # =======================
    
    @app.route('/validate-email', methods=['POST'])
    def validate_email_route():
        data = request.get_json()
        email = data.get('email', '').lower().strip()
        
        validator = RegistrationValidator()
        valid, message = validator.validate_email_format(email)
        
        if valid:
            try:
                from models import User
                existing_user = User.query.filter_by(email=email).first()
                if existing_user:
                    return jsonify({'valid': False, 'message': 'This email is already registered'})
            except Exception:
                pass
        
        return jsonify({'valid': valid, 'message': message})

    @app.route('/validate-password', methods=['POST'])
    def validate_password_route():
        data = request.get_json()
        password = data.get('password', '')
        
        validator = RegistrationValidator()
        valid, message = validator.validate_password_strength(password)
        return jsonify({'valid': valid, 'message': message})
    
    # =======================
    # PROTECTED ROUTES
    # =======================
    
    @app.route('/dashboard')
    @login_required
    def dashboard():
        """User dashboard"""
        from models import User, Subscription
        
        user = User.query.get(current_user.id)
        subscription = Subscription.query.filter_by(user_id=current_user.id).first()
        
        can_use_ai = False
        if subscription:
            can_use_ai = subscription.tier in ['pro', 'premium', 'enterprise']
        elif is_feature_enabled('free_tier'):
            can_use_ai = True
        
        # Get user insights
        user_insights = {}
        if is_feature_enabled('insights') and is_feature_enabled('personalization'):
            try:
                from personalization import create_personalization_engine
                engine = create_personalization_engine(db.session)
                user_insights = engine.get_user_insights(str(current_user.id))
            except Exception as e:
                app.logger.debug(f"Insights load failed: {e}")
        
        return render_template('dashboard.html', 
                             user=user, 
                             subscription=subscription, 
                             can_use_ai=can_use_ai,
                             insights=user_insights)
    
    @app.route('/admin')
    @login_required
    def admin_dashboard():
        """Admin dashboard"""
        if not current_user.is_admin:
            return redirect(url_for('dashboard'))
        
        from models import User, Subscription, EmailSummary, KnowledgeGraph, UserBehavior
        
        stats = {
            'total_users': User.query.count(),
            'active_subscriptions': Subscription.query.filter_by(status='active').count(),
            'total_summaries': EmailSummary.query.count(),
            'knowledge_entries': KnowledgeGraph.query.count() if hasattr(KnowledgeGraph, 'query') else 0,
            'user_behaviors': UserBehavior.query.count()
        }
        
        return render_template('admin.html', stats=stats, config=current_config)
    
    @app.route('/insights')
    @login_required
    def insights_dashboard():
        """User insights dashboard"""
        if not is_feature_enabled('insights'):
            return redirect(url_for('dashboard'))
        
        try:
            from personalization import create_personalization_engine
            engine = create_personalization_engine(db.session)
            insights = engine.get_user_insights(str(current_user.id))
        except Exception as e:
            app.logger.error(f"Insights error: {e}")
            insights = {}
        
        return render_template('insights.html',
                             insights=insights,
                             user_initials=current_user.email[:2].upper() if current_user.email else 'US')
    
    # =======================
    # API ROUTES
    # =======================
    
    @app.route('/api/health')
    @limiter.exempt
    def health_check():
        return jsonify({
            'status': 'healthy',
            'timestamp': datetime.utcnow().isoformat(),
            'version': getattr(current_config, 'APP_VERSION', '1.0.0'),
            'environment': os.environ.get('FLASK_ENV', 'development'),
            'features': {
                'personalization': is_feature_enabled('personalization'),
                'insights': is_feature_enabled('insights'),
                'ai_summaries': is_feature_enabled('ai_summaries'),
                'knowledge_graph': is_feature_enabled('knowledge_graph')
            }
        })

# Create application instance
app = create_app()

def initialize_application():
    """Initialize application"""
    with app.app_context():
        # Create database tables
        db.create_all()
        app.logger.info(' Database tables created')
        
        # Initialize services
        if is_feature_enabled('ai_summaries'):
            try:
                from email_processor import initialize_ai_services
                initialize_ai_services()
                app.logger.info(' AI services initialized')
            except Exception as e:
                app.logger.warning(f'AI services init: {e}')
        
        if is_feature_enabled('knowledge_graph'):
            try:
                from knowledge_engine import initialize_knowledge_base
                initialize_knowledge_base()
                app.logger.info(' Knowledge base initialized')
            except Exception as e:
                app.logger.warning(f'Knowledge base init: {e}')
        
        if is_feature_enabled('personalization'):
            try:
                from personalization import create_personalization_engine
                engine = create_personalization_engine(db.session)
                app.logger.info(' Personalization engine initialized')
            except Exception as e:
                app.logger.warning(f'Personalization init: {e}')
        
        app.logger.info(f' Application initialized: {current_config.APP_NAME}')

if __name__ == '__main__':
    # Initialize application
    initialize_application()
    
    # Log startup information
    app.logger.info('=== GMAIL AI SUMMARIZER STARTED ===')
    app.logger.info(f'App: {current_config.APP_NAME}')
    app.logger.info(f'Env: {os.environ.get("FLASK_ENV", "development")}')
    app.logger.info(f'Debug: {current_config.DEBUG}')
    
    # Run application
    app.run(
        host=os.environ.get('HOST', '0.0.0.0'),
        port=int(os.environ.get('PORT', 5000)),
        debug=current_config.DEBUG
    )