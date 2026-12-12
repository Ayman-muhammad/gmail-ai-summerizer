"""
Authentication Routes for Gmail AI Summarizer

OAuth 2.0 implementation with Google OAuth, session management,
and secure token handling for the self-learning email system.
"""

import json
import requests
from datetime import datetime, timedelta
from .security_utils import AuthException

from flask import Blueprint, request, redirect, url_for, session, jsonify, current_app
from flask_login import login_user, logout_user, login_required, current_user
from urllib.parse import urlencode
import logging
from typing import Dict, Any, Optional

# NOTE: avoid importing `db` at module import time to prevent circular-imports
# from app -> auth.routes -> app. Import db lazily inside functions where needed.

# Use relative import for security utils to avoid package vs module name conflicts
from .security_utils import (
    SecurityUtils, OAuthManager, DataEncryption,
    token_required, generate_secure_password
)

# Initialize components (these are lightweight; they shouldn't import app)
security_utils = SecurityUtils()
oauth_manager = OAuthManager()
data_encryption = DataEncryption()

logger = logging.getLogger(__name__)

# Create auth blueprint - FIXED: Make sure this matches what templates expect
auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

# Google OAuth endpoints
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USER_INFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "openid"
]

class AuthService:
    """
    Authentication service handling OAuth flows and user management
    """
    
    def __init__(self):
        self.security_utils = SecurityUtils()
        self.oauth_manager = OAuthManager()
    
    def initiate_google_oauth(self) -> str:
        """
        Initiate Google OAuth flow
        
        Returns:
            OAuth authorization URL
        """
        try:
            # Generate secure state parameter
            state = self.oauth_manager.generate_state_parameter()
            
            # Build authorization URL
            params = {
                'client_id': self.oauth_manager.client_id,
                'redirect_uri': self.oauth_manager.redirect_uri,
                'response_type': 'code',
                'scope': ' '.join(GOOGLE_SCOPES),
                'state': state,
                'access_type': 'offline',  # Request refresh token
                'prompt': 'consent'  # Force consent screen for refresh token
            }
            
            auth_url = f"{GOOGLE_AUTH_URL}?{urlencode(params)}"
            logger.info(f"OAuth initiated with state: {state}")
            
            return auth_url
            
        except Exception as e:
            logger.error(f"OAuth initiation failed: {str(e)}")
            raise AuthException("Failed to initiate OAuth flow")
    
    def handle_google_callback(self, code: str, state: str) -> Dict[str, Any]:
        """
        Handle OAuth callback and exchange code for tokens
        
        Args:
            code: Authorization code from Google
            state: State parameter for CSRF protection
            
        Returns:
            User data and tokens
        """
        try:
            # Validate state parameter
            if not self.oauth_manager.validate_state_parameter(state):
                raise AuthException("Invalid state parameter")
            
            # Exchange code for tokens
            token_data = self._exchange_code_for_tokens(code)
            
            # Get user info from Google
            user_info = self._get_google_user_info(token_data['access_token'])
            
            # Create or update user in database
            user = self._create_or_update_user(user_info, token_data)
            
            # Generate application JWT token
            app_token = self._generate_application_token(user)
            
            logger.info(f"User authenticated: {user.email}")
            
            return {
                'user': user.to_dict(),
                'token': app_token,
                'requires_setup': not getattr(user, "gmail_connected", False)
            }
            
        except AuthException:
            # Re-raise AuthException unchanged so caller can respond accordingly
            raise
        except Exception as e:
            logger.error(f"OAuth callback failed: {str(e)}")
            raise AuthException("Authentication failed")
    
    def _exchange_code_for_tokens(self, code: str) -> Dict[str, Any]:
        """
        Exchange authorization code for access tokens
        
        Args:
            code: Authorization code
            
        Returns:
            Token data from Google
        """
        try:
            token_payload = {
                'client_id': self.oauth_manager.client_id,
                'client_secret': self.oauth_manager.client_secret,
                'code': code,
                'grant_type': 'authorization_code',
                'redirect_uri': self.oauth_manager.redirect_uri
            }
            
            response = requests.post(GOOGLE_TOKEN_URL, data=token_payload, timeout=30)
            response.raise_for_status()
            
            token_data = response.json()
            
            # Add expiration timestamp
            if 'expires_in' in token_data:
                token_data['expires_at'] = (datetime.utcnow() + 
                    timedelta(seconds=token_data['expires_in'])
                ).isoformat()  # store in ISO string for DB compatibility
            
            logger.debug("Successfully exchanged code for tokens")
            return token_data
            
        except requests.RequestException as e:
            logger.error(f"Token exchange failed: {str(e)}")
            raise AuthException("Failed to exchange authorization code")
    
    def _get_google_user_info(self, access_token: str) -> Dict[str, Any]:
        """
        Get user profile information from Google
        
        Args:
            access_token: Google access token
            
        Returns:
            User profile data
        """
        try:
            headers = {'Authorization': f'Bearer {access_token}'}
            response = requests.get(GOOGLE_USER_INFO_URL, headers=headers, timeout=30)
            response.raise_for_status()
            
            user_info = response.json()
            logger.debug(f"Retrieved user info for: {user_info.get('email')}")
            
            return user_info
            
        except requests.RequestException as e:
            logger.error(f"User info fetch failed: {str(e)}")
            raise AuthException("Failed to fetch user information")
    
    def _create_or_update_user(self, user_info: Dict[str, Any], token_data: Dict[str, Any]):
        """
        Create or update user in database
        
        Args:
            user_info: Google user profile data
            token_data: OAuth token data
            
        Returns:
            User model instance
        """
        # Import db and User lazily to avoid circular imports at module load time
        from models import User as ModelUser
        try:
            # get db from app import here (lazy)
            from app import db as app_db
        except Exception:
            # last-resort: use current_app extensions (shouldn't be necessary if app sets up db)
            app_db = getattr(current_app, 'db', None)

        try:
            email = user_info['email']
            
            # Find existing user or create new one
            user = ModelUser.query.filter_by(email=email).first()
            
            if user:
                # Update existing user
                user.name = user_info.get('name', user.name)
                user.picture = user_info.get('picture', user.picture)
                user.last_login = datetime.utcnow()
                logger.info(f"Updated existing user: {email}")
            else:
                # Create new user
                user = ModelUser(
                    email=email,
                    name=user_info.get('name', ''),
                    picture=user_info.get('picture'),
                    gmail_address=email,  # Assume primary email is Gmail
                    subscription_tier='free',
                    gmail_connected=True,
                    last_login=datetime.utcnow()
                )
                # prefer app_db.session if available
                if app_db is not None:
                    app_db.session.add(user)
                else:
                    # fallback to ModelUser.query.session if available
                    try:
                        ModelUser.query.session.add(user)
                    except Exception:
                        raise
                logger.info(f"Created new user: {email}")
            
            # Secure and store OAuth tokens
            secured_tokens = self.oauth_manager.secure_oauth_tokens(token_data)
            user.oauth_tokens = secured_tokens
            
            # commit using app_db when available
            if app_db is not None:
                app_db.session.commit()
            else:
                try:
                    ModelUser.query.session.commit()
                except Exception:
                    # as last resort, ignore (will raise elsewhere)
                    pass

            return user
            
        except Exception as e:
            # rollback attempt
            try:
                if app_db is not None:
                    app_db.session.rollback()
                else:
                    ModelUser.query.session.rollback()
            except Exception:
                pass
            logger.error(f"User creation/update failed: {str(e)}")
            raise AuthException("Failed to create/update user")
    
    def _generate_application_token(self, user):
        """
        Generate application JWT token
        
        Args:
            user: User model instance
            
        Returns:
            JWT token
        """
        try:
            payload = {
                'user_id': user.id,
                'email': user.email,
                'name': user.name,
                'subscription_tier': getattr(user, 'subscription_tier', None),
                'role': getattr(user, 'role', None)
            }
            
            token = self.security_utils.generate_token(payload, expires_hours=24)
            return token
            
        except Exception as e:
            logger.error(f"Token generation failed: {str(e)}")
            raise AuthException("Failed to generate application token")
    
    def refresh_access_token(self, user) -> bool:
        """
        Refresh expired access token using refresh token
        
        Args:
            user: User model instance
            
        Returns:
            Boolean indicating success
        """
        try:
            if not getattr(user, 'oauth_tokens', None) or 'refresh_token_encrypted' not in user.oauth_tokens:
                return False
            
            # Decrypt refresh token
            decrypted_tokens = self.oauth_manager.decrypt_oauth_tokens(user.oauth_tokens)
            refresh_token = decrypted_tokens.get('refresh_token')
            
            if not refresh_token:
                return False
            
            # Request new tokens
            token_payload = {
                'client_id': self.oauth_manager.client_id,
                'client_secret': self.oauth_manager.client_secret,
                'refresh_token': refresh_token,
                'grant_type': 'refresh_token'
            }
            
            response = requests.post(GOOGLE_TOKEN_URL, data=token_payload, timeout=30)
            response.raise_for_status()
            
            new_token_data = response.json()
            
            # Update user tokens
            if 'access_token' in new_token_data:
                # Preserve refresh token if not provided in response
                if 'refresh_token' not in new_token_data and 'refresh_token' in decrypted_tokens:
                    new_token_data['refresh_token'] = decrypted_tokens['refresh_token']
                
                secured_tokens = self.oauth_manager.secure_oauth_tokens(new_token_data)
                user.oauth_tokens = secured_tokens
                user.last_token_refresh = datetime.utcnow()
                
                # commit lazily
                try:
                    from app import db as app_db
                    app_db.session.commit()
                except Exception:
                    try:
                        from models import User as ModelUser
                        ModelUser.query.session.commit()
                    except Exception:
                        pass

                logger.info(f"Refreshed access token for user: {getattr(user, 'email', 'unknown')}")
                return True
            
            return False
            
        except Exception as e:
            logger.error(f"Token refresh failed for user {getattr(user, 'email', 'unknown')}: {str(e)}")
            return False
    
    def validate_user_tokens(self, user) -> bool:
        """
        Validate and refresh user tokens if needed
        
        Args:
            user: User model instance
            
        Returns:
            Boolean indicating valid tokens
        """
        try:
            if not getattr(user, 'oauth_tokens', None):
                return False
            
            # Check token expiration
            expires_at = user.oauth_tokens.get('expires_at')
            if expires_at and isinstance(expires_at, str):
                try:
                    expires_at = datetime.fromisoformat(expires_at.replace('Z', '+00:00'))
                except Exception:
                    expires_at = None
            
            # Refresh if expired or expiring soon (within 5 minutes)
            if not expires_at or expires_at <= datetime.utcnow() + timedelta(minutes=5):
                return self.refresh_access_token(user)
            
            return True
            
        except Exception as e:
            logger.error(f"Token validation failed for user {getattr(user, 'email', 'unknown')}: {str(e)}")
            return False
    
    def logout_user(self, user, token: str) -> bool:
        """
        Logout user and revoke tokens
        
        Args:
            user: User model instance
            token: JWT token to revoke
            
        Returns:
            Boolean indicating success
        """
        try:
            # Revoke application token
            self.security_utils.revoke_token(token)
            
            # Optionally revoke Google tokens (commented for user convenience)
            # self._revoke_google_tokens(user)
            
            logger.info(f"User logged out: {getattr(user, 'email', 'unknown')}")
            return True
            
        except Exception as e:
            logger.error(f"Logout failed for user {getattr(user, 'email', 'unknown')}: {str(e)}")
            return False
    
    def _revoke_google_tokens(self, user) -> bool:
        """
        Revoke Google OAuth tokens
        
        Args:
            user: User model instance
            
        Returns:
            Boolean indicating success
        """
        try:
            if not getattr(user, 'oauth_tokens', None):
                return True
            
            decrypted_tokens = self.oauth_manager.decrypt_oauth_tokens(user.oauth_tokens)
            access_token = decrypted_tokens.get('access_token')
            
            if access_token:
                revoke_url = "https://oauth2.googleapis.com/revoke"
                params = {'token': access_token}
                response = requests.post(revoke_url, params=params, timeout=10)
                response.raise_for_status()
                
                logger.debug(f"Revoked Google tokens for user: {getattr(user, 'email', 'unknown')}")
            
            return True
            
        except Exception as e:
            logger.warning(f"Google token revocation failed: {str(e)}")
            return False


# Initialize auth service
auth_service = AuthService()


# Routes - FIXED: Added explicit endpoint names for better URL generation
@auth_bp.route('/google', endpoint='google_auth')
def google_auth():
    """
    Initiate Google OAuth flow
    """
    try:
        auth_url = auth_service.initiate_google_oauth()
        return redirect(auth_url)
    except AuthException as e:
        return jsonify({'error': str(e)}), 400


@auth_bp.route('/google/callback', endpoint='google_callback')
def google_callback():
    """
    Handle Google OAuth callback
    """
    try:
        code = request.args.get('code')
        state = request.args.get('state')
        error = request.args.get('error')
        
        if error:
            logger.error(f"OAuth error: {error}")
            return redirect(f"/?error=auth_failed")
        
        if not code or not state:
            logger.error("Missing code or state in callback")
            return redirect(f"/?error=invalid_callback")
        
        # Process authentication
        auth_result = auth_service.handle_google_callback(code, state)
        
        # Store in session (optional, for traditional web apps)
        session['user_id'] = auth_result['user']['id']
        session['user_email'] = auth_result['user']['email']
        session['user_token'] = auth_result['token']
        
        # Redirect to dashboard with token
        redirect_url = f"/dashboard?token={auth_result['token']}"
        
        # If initial setup is required
        if auth_result.get('requires_setup'):
            redirect_url = f"/setup?token={auth_result['token']}"
        
        return redirect(redirect_url)
        
    except AuthException as e:
        logger.error(f"Authentication failed: {str(e)}")
        return redirect(f"/?error=auth_failed")
    except Exception as e:
        logger.error(f"Unexpected error in callback: {str(e)}")
        return redirect(f"/?error=server_error")


@auth_bp.route('/login', endpoint='login')
def login():
    """
    Login page - redirects to Google OAuth
    """
    try:
        auth_url = auth_service.initiate_google_oauth()
        return redirect(auth_url)
    except AuthException as e:
        return jsonify({'error': str(e)}), 400


@auth_bp.route('/logout', endpoint='logout')
@token_required
def logout():
    """
    Logout user and clear session
    """
    try:
        # Get user from token
        user_data = getattr(request, 'current_user', None)
        user_id = user_data.get('user_id') if user_data else None
        
        if not user_id and hasattr(current_user, 'is_authenticated') and current_user.is_authenticated:
            user_id = getattr(current_user, 'id', None)

        # Lazy import
        from models import User as ModelUser
        user = ModelUser.query.get(user_id) if user_id else None
        
        token = request.headers.get('Authorization', '').replace('Bearer ', '') or session.get('user_token')
        
        if user and token:
            auth_service.logout_user(user, token)
        
        # Clear session
        session.clear()
        logout_user()
        
        return jsonify({
            'message': 'Successfully logged out',
            'redirect': '/'
        })
        
    except Exception as e:
        logger.error(f"Logout error: {str(e)}")
        return jsonify({'error': 'Logout failed'}), 500


@auth_bp.route('/profile', endpoint='get_profile')
@token_required
def get_profile():
    """
    Get current user profile
    """
    try:
        user_data = getattr(request, 'current_user', None)
        user_id = user_data.get('user_id') if user_data else None
        
        if not user_id and hasattr(current_user, 'is_authenticated') and current_user.is_authenticated:
            user_id = getattr(current_user, 'id', None)

        from models import User as ModelUser
        user = ModelUser.query.get(user_id) if user_id else None
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        return jsonify({
            'user': user.to_dict(),
            'gmail_connected': getattr(user, 'gmail_connected', False),
            'subscription_status': getattr(user, 'subscription_tier', None)
        })
        
    except Exception as e:
        logger.error(f"Profile fetch error: {str(e)}")
        return jsonify({'error': 'Failed to fetch profile'}), 500


@auth_bp.route('/profile/update', methods=['PUT'], endpoint='update_profile')
@token_required
def update_profile():
    """
    Update user profile
    """
    try:
        user_data = getattr(request, 'current_user', None)
        user_id = user_data.get('user_id') if user_data else None
        
        if not user_id and hasattr(current_user, 'is_authenticated') and current_user.is_authenticated:
            user_id = getattr(current_user, 'id', None)

        from models import User as ModelUser
        try:
            from app import db as app_db
        except Exception:
            app_db = None

        user = ModelUser.query.get(user_id) if user_id else None
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        data = request.get_json() or {}
        
        # Update allowed fields
        if 'name' in data:
            user.name = data['name']
        if 'preferences' in data:
            prefs = data['preferences'] if isinstance(data['preferences'], dict) else {}
            user.preferences = {**(getattr(user, 'preferences', {}) or {}), **prefs}
        
        # Commit changes
        try:
            if app_db is not None:
                app_db.session.commit()
            else:
                ModelUser.query.session.commit()
        except Exception:
            try:
                ModelUser.query.session.commit()
            except Exception:
                pass
        
        return jsonify({
            'message': 'Profile updated successfully',
            'user': user.to_dict()
        })
        
    except Exception as e:
        try:
            from app import db as app_db
            app_db.session.rollback()
        except Exception:
            try:
                from models import User as ModelUser
                ModelUser.query.session.rollback()
            except Exception:
                pass
        logger.error(f"Profile update error: {str(e)}")
        return jsonify({'error': 'Failed to update profile'}), 500


@auth_bp.route('/tokens/validate', endpoint='validate_tokens')
@token_required
def validate_tokens():
    """
    Validate and refresh OAuth tokens if needed
    """
    try:
        user_data = getattr(request, 'current_user', None)
        user_id = user_data.get('user_id') if user_data else None
        
        if not user_id and hasattr(current_user, 'is_authenticated') and current_user.is_authenticated:
            user_id = getattr(current_user, 'id', None)

        from models import User as ModelUser
        user = ModelUser.query.get(user_id) if user_id else None
        
        if not user:
            return jsonify({'error': 'User not found'}), 404
        
        tokens_valid = auth_service.validate_user_tokens(user)
        
        return jsonify({
            'tokens_valid': tokens_valid,
            'gmail_connected': getattr(user, 'gmail_connected', False)
        })
        
    except Exception as e:
        logger.error(f"Token validation error: {str(e)}")
        return jsonify({'error': 'Token validation failed'}), 500


@auth_bp.route('/status', endpoint='auth_status')
@token_required
def auth_status():
    """
    Check authentication status
    """
    try:
        return jsonify({
            'authenticated': True,
            'user': getattr(request, 'current_user', None),
            'gmail_connected': True
        })
    except Exception as e:
        logger.error(f"Auth status error: {str(e)}")
        return jsonify({'authenticated': False}), 401


# Additional routes for template compatibility
@auth_bp.route('/')
def auth_index():
    """Auth index page"""
    return redirect(url_for('auth.login'))


# Error handlers
@auth_bp.errorhandler(AuthException)
def handle_auth_exception(e):
    """Handle authentication exceptions"""
    return jsonify({'error': str(e)}), 400


@auth_bp.errorhandler(500)
def handle_server_error(e):
    """Handle server errors"""
    logger.error(f"Server error in auth routes: {str(e)}")
    return jsonify({'error': 'Internal server error'}), 500


logger.info("Authentication routes initialized successfully")