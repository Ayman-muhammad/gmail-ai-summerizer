import os
import logging
from datetime import datetime, timedelta
from flask import Blueprint, request, redirect, url_for, session, jsonify, flash, current_app
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from authlib.integrations.flask_client import OAuth
from authlib.oauth2 import OAuth2Error
from werkzeug.security import generate_password_hash, check_password_hash
import secrets
import urllib.parse

# Import from our structure
from models import db, User, Subscription, PlanTier, SubscriptionStatus

# Initialize Blueprint
auth_blueprint = Blueprint('auth', __name__)

# Initialize extensions
login_manager = LoginManager()
oauth = OAuth()

# =======================
# GOOGLE OAUTH SETUP
# =======================

def init_oauth(app):
    """Initialize OAuth with Google"""
    oauth.init_app(app)
    
    google = oauth.register(
        name='google',
        client_id=app.config['GOOGLE_CLIENT_ID'],
        client_secret=app.config['GOOGLE_CLIENT_SECRET'],
        server_metadata_url='https://accounts.google.com/.well-known/openid_configuration',
        client_kwargs={
            'scope': ' '.join(app.config['GOOGLE_SCOPES']),
            'prompt': 'select_account'
        }
    )
    return google

@login_manager.user_loader
def load_user(user_id):
    """Load user for Flask-Login"""
    return User.query.get(user_id)

# =======================
# GOOGLE OAUTH ROUTES
# =======================

@auth_blueprint.route('/login')
def login():
    """Initiate Google OAuth login"""
    try:
        google = init_oauth(current_app)
        redirect_uri = url_for('auth.google_callback', _external=True)
        
        # Generate state for security
        state = secrets.token_urlsafe(16)
        session['oauth_state'] = state
        
        return google.authorize_redirect(redirect_uri, state=state)
    
    except Exception as e:
        logging.error(f"Login initiation error: {e}")
        flash('Authentication service temporarily unavailable', 'error')
        return redirect(url_for('index'))

@auth_blueprint.route('/google/callback')
def google_callback():
    """Google OAuth callback handler"""
    try:
        # Verify state to prevent CSRF
        if session.get('oauth_state') != request.args.get('state'):
            flash('Authentication security check failed', 'error')
            return redirect(url_for('index'))
        
        google = init_oauth(current_app)
        token = google.authorize_access_token()
        
        if not token:
            flash('Authentication failed', 'error')
            return redirect(url_for('index'))
        
        # Get user info from Google
        user_info = google.get('https://www.googleapis.com/oauth2/v3/userinfo').json()
        
        if not user_info.get('email_verified', False):
            flash('Please verify your email with Google first', 'error')
            return redirect(url_for('index'))
        
        # Find or create user
        user = handle_user_authentication(user_info, token)
        
        if user:
            login_user(user, remember=True)
            user.last_login = datetime.utcnow()
            db.session.commit()
            
            flash(f'Welcome back, {user.name}!', 'success')
            logging.info(f"User logged in: {user.email}")
            
            # Redirect to intended page or dashboard
            next_page = session.pop('next', None) or url_for('dashboard')
            return redirect(next_page)
        else:
            flash('Account creation failed', 'error')
            return redirect(url_for('index'))
            
    except OAuth2Error as e:
        logging.error(f"OAuth error: {e}")
        flash('Authentication failed - please try again', 'error')
        return redirect(url_for('index'))
    except Exception as e:
        logging.error(f"Unexpected auth error: {e}")
        flash('An unexpected error occurred', 'error')
        return redirect(url_for('index'))

def handle_user_authentication(user_info, token):
    """Handle user creation/update during authentication"""
    try:
        email = user_info['email']
        google_id = user_info['sub']
        name = user_info.get('name', email.split('@')[0])
        avatar_url = user_info.get('picture')
        
        # Find existing user by Google ID or email
        user = User.query.filter(
            (User.google_id == google_id) | (User.email == email)
        ).first()
        
        if user:
            # Update existing user
            user.google_id = google_id
            user.avatar_url = avatar_url
            user.name = name
            user.email_verified = True
        else:
            # Create new user
            user = User(
                email=email,
                google_id=google_id,
                name=name,
                avatar_url=avatar_url,
                email_verified=True,
                is_active=True
            )
            db.session.add(user)
            
            # Create free subscription
            subscription = Subscription(
                user_id=user.id,
                tier=PlanTier.FREE,
                status=SubscriptionStatus.ACTIVE
            )
            db.session.add(subscription)
            
            # Create user behavior tracking
            from models import UserBehavior
            user_behavior = UserBehavior(user_id=user.id)
            db.session.add(user_behavior)
            
            logging.info(f"New user created: {email}")
        
        db.session.commit()
        return user
        
    except Exception as e:
        db.session.rollback()
        logging.error(f"User authentication error: {e}")
        return None

# =======================
# SESSION MANAGEMENT
# =======================

@auth_blueprint.route('/logout')
@login_required
def logout():
    """Logout user and clear session"""
    try:
        user_email = current_user.email
        logout_user()
        session.clear()
        
        logging.info(f"User logged out: {user_email}")
        flash('You have been logged out successfully', 'info')
        
    except Exception as e:
        logging.error(f"Logout error: {e}")
    
    return redirect(url_for('index'))

@auth_blueprint.route('/session/refresh')
@login_required
def refresh_session():
    """Refresh user session"""
    try:
        # Update last activity
        current_user.usage_stats['last_activity'] = datetime.utcnow().isoformat()
        db.session.commit()
        
        return jsonify({
            'status': 'success',
            'message': 'Session refreshed',
            'user': {
                'email': current_user.email,
                'name': current_user.name,
                'is_admin': current_user.is_admin
            }
        })
    except Exception as e:
        logging.error(f"Session refresh error: {e}")
        return jsonify({'error': 'Session refresh failed'}), 500

# =======================
# PASSWORD AUTH (BACKUP)
# =======================

@auth_blueprint.route('/register', methods=['POST'])
def register_email():
    """Email/password registration (backup method)"""
    try:
        data = request.get_json()
        email = data.get('email')
        password = data.get('password')
        name = data.get('name', email.split('@')[0])
        
        if not email or not password:
            return jsonify({'error': 'Email and password required'}), 400
        
        # Check if user exists
        if User.query.filter_by(email=email).first():
            return jsonify({'error': 'Email already registered'}), 409
        
        # Create user
        user = User(
            email=email,
            name=name,
            is_active=True
        )
        user.set_password(password)
        
        db.session.add(user)
        
        # Create subscription
        subscription = Subscription(
            user_id=user.id,
            tier=PlanTier.FREE,
            status=SubscriptionStatus.ACTIVE
        )
        db.session.add(subscription)
        
        db.session.commit()
        
        login_user(user)
        
        return jsonify({
            'message': 'Registration successful',
            'user': {
                'id': user.id,
                'email': user.email,
                'name': user.name
            }
        })
        
    except Exception as e:
        db.session.rollback()
        logging.error(f"Registration error: {e}")
        return jsonify({'error': 'Registration failed'}), 500

@auth_blueprint.route('/login/email', methods=['POST'])
def login_email():
    """Email/password login (backup method)"""
    try:
        data = request.get_json()
        email = data.get('email')
        password = data.get('password')
        
        if not email or not password:
            return jsonify({'error': 'Email and password required'}), 400
        
        user = User.query.filter_by(email=email).first()
        
        if not user or not user.check_password(password):
            return jsonify({'error': 'Invalid credentials'}), 401
        
        if not user.is_active:
            return jsonify({'error': 'Account deactivated'}), 403
        
        login_user(user, remember=True)
        user.last_login = datetime.utcnow()
        db.session.commit()
        
        return jsonify({
            'message': 'Login successful',
            'user': {
                'id': user.id,
                'email': user.email,
                'name': user.name,
                'is_admin': user.is_admin
            }
        })
        
    except Exception as e:
        logging.error(f"Email login error: {e}")
        return jsonify({'error': 'Login failed'}), 500

# =======================
# ACCOUNT MANAGEMENT
# =======================

@auth_blueprint.route('/account', methods=['GET'])
@login_required
def get_account():
    """Get current user account info"""
    try:
        subscription = Subscription.query.filter_by(user_id=current_user.id).first()
        
        return jsonify({
            'user': {
                'id': current_user.id,
                'email': current_user.email,
                'name': current_user.name,
                'avatar_url': current_user.avatar_url,
                'is_admin': current_user.is_admin,
                'created_at': current_user.created_at.isoformat(),
                'last_login': current_user.last_login.isoformat() if current_user.last_login else None
            },
            'subscription': subscription.to_dict() if subscription else None,
            'usage': current_user.usage_stats
        })
        
    except Exception as e:
        logging.error(f"Get account error: {e}")
        return jsonify({'error': 'Failed to get account info'}), 500

@auth_blueprint.route('/account', methods=['PUT'])
@login_required
def update_account():
    """Update user account settings"""
    try:
        data = request.get_json()
        
        if 'name' in data:
            current_user.name = data['name']
        
        if 'learning_preferences' in data:
            current_user.learning_preferences = {
                **current_user.learning_preferences,
                **data['learning_preferences']
            }
        
        current_user.updated_at = datetime.utcnow()
        db.session.commit()
        
        return jsonify({
            'message': 'Account updated successfully',
            'user': {
                'name': current_user.name,
                'learning_preferences': current_user.learning_preferences
            }
        })
        
    except Exception as e:
        db.session.rollback()
        logging.error(f"Update account error: {e}")
        return jsonify({'error': 'Failed to update account'}), 500

@auth_blueprint.route('/account/deactivate', methods=['POST'])
@login_required
def deactivate_account():
    """Deactivate user account"""
    try:
        current_user.is_active = False
        current_user.updated_at = datetime.utcnow()
        
        # Cancel subscription if exists
        subscription = Subscription.query.filter_by(user_id=current_user.id).first()
        if subscription:
            subscription.status = SubscriptionStatus.CANCELED
        
        db.session.commit()
        logout_user()
        
        logging.info(f"Account deactivated: {current_user.email}")
        
        return jsonify({
            'message': 'Account deactivated successfully'
        })
        
    except Exception as e:
        db.session.rollback()
        logging.error(f"Account deactivation error: {e}")
        return jsonify({'error': 'Failed to deactivate account'}), 500

# =======================
# ADMIN AUTH ROUTES
# =======================

@auth_blueprint.route('/admin/users')
@login_required
def admin_users():
    """Admin user management (protected by admin check in route)"""
    if not current_user.is_admin:
        return jsonify({'error': 'Admin access required'}), 403
    
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        
        users = User.query.order_by(User.created_at.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )
        
        return jsonify({
            'users': [{
                'id': user.id,
                'email': user.email,
                'name': user.name,
                'is_admin': user.is_admin,
                'is_active': user.is_active,
                'created_at': user.created_at.isoformat(),
                'last_login': user.last_login.isoformat() if user.last_login else None
            } for user in users.items],
            'total': users.total,
            'pages': users.pages,
            'current_page': page
        })
        
    except Exception as e:
        logging.error(f"Admin users error: {e}")
        return jsonify({'error': 'Failed to get users'}), 500

@auth_blueprint.route('/admin/users/<user_id>/toggle-admin', methods=['POST'])
@login_required
def toggle_admin(user_id):
    """Toggle admin status for user"""
    if not current_user.is_admin:
        return jsonify({'error': 'Admin access required'}), 403
    
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        user.is_admin = not user.is_admin
        db.session.commit()
        
        action = "granted" if user.is_admin else "revoked"
        logging.info(f"Admin privileges {action} for user: {user.email}")
        
        return jsonify({
            'message': f'Admin privileges {action}',
            'user': {
                'id': user.id,
                'email': user.email,
                'is_admin': user.is_admin
            }
        })
        
    except Exception as e:
        db.session.rollback()
        logging.error(f"Toggle admin error: {e}")
        return jsonify({'error': 'Failed to update admin status'}), 500

# =======================
# SECURITY MIDDLEWARE
# =======================

@auth_blueprint.before_app_request
def check_active_session():
    """Check and refresh session before each request"""
    if current_user.is_authenticated:
        # Update last activity every 5 minutes
        last_activity = current_user.usage_stats.get('last_activity')
        if last_activity:
            last_active = datetime.fromisoformat(last_activity)
            if (datetime.utcnow() - last_active) > timedelta(minutes=5):
                current_user.usage_stats['last_activity'] = datetime.utcnow().isoformat()
                db.session.commit()

@auth_blueprint.before_app_request
def redirect_to_login_if_required():
    """Redirect to login for protected routes"""
    if not current_user.is_authenticated and request.endpoint and \
       not request.endpoint.startswith('auth.') and \
       not request.endpoint.startswith('static'):
        session['next'] = request.url

# =======================
# ERROR HANDLERS
# =======================

@auth_blueprint.errorhandler(401)
def unauthorized_error(error):
    """Handle unauthorized access"""
    if request.headers.get('Content-Type') == 'application/json':
        return jsonify({'error': 'Authentication required'}), 401
    return redirect(url_for('auth.login'))

@auth_blueprint.errorhandler(403)
def forbidden_error(error):
    """Handle forbidden access"""
    if request.headers.get('Content-Type') == 'application/json':
        return jsonify({'error': 'Access forbidden'}), 403
    flash('You do not have permission to access this page', 'error')
    return redirect(url_for('dashboard'))

# =======================
# HEALTH CHECK
# =======================

@auth_blueprint.route('/health')
def auth_health():
    """Auth service health check"""
    return jsonify({
        'status': 'healthy',
        'service': 'authentication',
        'timestamp': datetime.utcnow().isoformat()
    })

# =======================
# INITIALIZATION
# =======================

def init_auth(app):
    """Initialize authentication system with Flask app"""
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message_category = 'info'
    
    # Register blueprint
    app.register_blueprint(auth_blueprint, url_prefix='/auth')
    
    logging.info("✅ Authentication system initialized successfully!")

print("✅ AUTH.PY READY - PROFESSIONAL AUTHENTICATION SYSTEM BUILT!")
