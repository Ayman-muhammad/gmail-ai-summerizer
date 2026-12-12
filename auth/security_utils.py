"""
Security Utilities for Gmail AI Summarizer

Advanced security layer with encryption, JWT management, and OAuth security.
Built for enterprise-grade security and privacy requirements.
"""

import os
import jwt
import secrets
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, Union
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import base64
import logging
from functools import wraps
from flask import request, jsonify, current_app
import redis
import hashlib

logger = logging.getLogger(__name__)

class SecurityUtils:
    """
    Core security utilities for encryption, JWT, and security operations
    """
    
    def __init__(self):
        self.jwt_secret = os.getenv('JWT_SECRET_KEY', self._generate_default_secret())
        self.encryption_key = self._derive_encryption_key()
        self.fernet = Fernet(self.encryption_key)
        self.redis_client = redis.from_url(os.getenv('REDIS_URL', 'redis://localhost:6379'))
        
    def _generate_default_secret(self) -> str:
        """Generate a secure default secret if not provided"""
        secret = base64.urlsafe_b64encode(os.urandom(32)).decode()
        logger.warning("Using auto-generated JWT secret - set JWT_SECRET_KEY in production")
        return secret
    
    def _derive_encryption_key(self) -> bytes:
        """Derive encryption key from environment or generate secure one"""
        env_key = os.getenv('ENCRYPTION_KEY')
        if env_key:
            # Use existing key
            return base64.urlsafe_b64encode(env_key.encode().ljust(32)[:32])
        else:
            # Generate new key
            key = Fernet.generate_key()
            logger.warning("Using auto-generated encryption key - set ENCRYPTION_KEY in production")
            return key
    
    def generate_token(self, payload: Dict[str, Any], expires_hours: int = 24) -> str:
        """
        Generate JWT token with enhanced security
        
        Args:
            payload: Token payload data
            expires_hours: Token expiration in hours
            
        Returns:
            Encoded JWT token
        """
        try:
            # Add security claims
            enhanced_payload = {
                **payload,
                'exp': datetime.utcnow() + timedelta(hours=expires_hours),
                'iat': datetime.utcnow(),
                'iss': 'gmail-ai-summarizer',
                'jti': secrets.token_urlsafe(16),  # Unique token ID
                'version': '1.0'
            }
            
            token = jwt.encode(
                enhanced_payload,
                self.jwt_secret,
                algorithm='HS256',
                headers={'alg': 'HS256', 'typ': 'JWT'}
            )
            
            # Store token in Redis for additional validation
            token_key = f"token:{enhanced_payload['jti']}"
            self.redis_client.setex(
                token_key,
                timedelta(hours=expires_hours),
                'valid'
            )
            
            logger.info(f"Token generated for user: {payload.get('email', 'unknown')}")
            return token
            
        except Exception as e:
            logger.error(f"Token generation failed: {str(e)}")
            raise SecurityException("Token generation failed")
    
    def validate_token(self, token: str) -> Dict[str, Any]:
        """
        Validate JWT token with comprehensive security checks
        
        Args:
            token: JWT token to validate
            
        Returns:
            Decoded token payload
            
        Raises:
            SecurityException: If token is invalid
        """
        try:
            # Basic format validation
            if not token or not isinstance(token, str):
                raise SecurityException("Invalid token format")
            
            # Check Redis for token revocation
            try:
                unverified_payload = jwt.decode(token, options={"verify_signature": False})
                token_id = unverified_payload.get('jti')
                if token_id and not self.redis_client.exists(f"token:{token_id}"):
                    raise SecurityException("Token revoked or expired")
            except jwt.PyJWTError:
                pass  # Will be caught in main decode
            
            # Full token validation
            payload = jwt.decode(
                token,
                self.jwt_secret,
                algorithms=['HS256'],
                options={'require': ['exp', 'iat', 'iss']}
            )
            
            # Additional security checks
            if payload.get('iss') != 'gmail-ai-summarizer':
                raise SecurityException("Invalid token issuer")
            
            # Check for suspicious rapid reuse
            self._check_token_reuse(payload)
            
            logger.debug(f"Token validated for user: {payload.get('email', 'unknown')}")
            return payload
            
        except jwt.ExpiredSignatureError:
            logger.warning("Token validation failed: expired")
            raise SecurityException("Token has expired")
        except jwt.InvalidTokenError as e:
            logger.warning(f"Token validation failed: {str(e)}")
            raise SecurityException("Invalid token")
        except Exception as e:
            logger.error(f"Token validation error: {str(e)}")
            raise SecurityException("Token validation failed")
    
    def _check_token_reuse(self, payload: Dict[str, Any]) -> None:
        """Check for suspicious token reuse patterns"""
        user_id = payload.get('user_id')
        token_time = datetime.fromtimestamp(payload.get('iat', 0))
        
        if user_id and token_time:
            # Implement rate limiting logic here
            pass
    
    def encrypt_data(self, data: str) -> str:
        """
        Encrypt sensitive data
        
        Args:
            data: Plaintext data to encrypt
            
        Returns:
            Base64 encoded encrypted data
        """
        try:
            if not data:
                return ""
                
            encrypted = self.fernet.encrypt(data.encode())
            return base64.urlsafe_b64encode(encrypted).decode()
            
        except Exception as e:
            logger.error(f"Data encryption failed: {str(e)}")
            raise SecurityException("Data encryption failed")
    
    def decrypt_data(self, encrypted_data: str) -> str:
        """
        Decrypt sensitive data
        
        Args:
            encrypted_data: Base64 encoded encrypted data
            
        Returns:
            Decrypted plaintext data
        """
        try:
            if not encrypted_data:
                return ""
                
            decoded = base64.urlsafe_b64decode(encrypted_data.encode())
            decrypted = self.fernet.decrypt(decoded)
            return decrypted.decode()
            
        except Exception as e:
            logger.error(f"Data decryption failed: {str(e)}")
            raise SecurityException("Data decryption failed")
    
    def hash_sensitive_data(self, data: str, salt: Optional[str] = None) -> Dict[str, str]:
        """
        Hash sensitive data with salt
        
        Args:
            data: Data to hash
            salt: Optional salt (generated if not provided)
            
        Returns:
            Dictionary with hash and salt
        """
        if salt is None:
            salt = secrets.token_hex(16)
        
        # Use strong hashing algorithm
        hasher = hashlib.pbkdf2_hmac(
            'sha256',
            data.encode(),
            salt.encode(),
            100000  # 100,000 iterations
        )
        
        return {
            'hash': base64.b64encode(hasher).decode(),
            'salt': salt
        }
    
    def verify_hash(self, data: str, hash_value: str, salt: str) -> bool:
        """
        Verify hashed data
        
        Args:
            data: Plaintext data to verify
            hash_value: Stored hash value
            salt: Salt used for hashing
            
        Returns:
            Boolean indicating if verification passed
        """
        try:
            new_hash = self.hash_sensitive_data(data, salt)
            return secrets.compare_digest(new_hash['hash'], hash_value)
        except Exception as e:
            logger.error(f"Hash verification failed: {str(e)}")
            return False
    
    def revoke_token(self, token: str) -> bool:
        """
        Revoke a JWT token
        
        Args:
            token: Token to revoke
            
        Returns:
            Boolean indicating success
        """
        try:
            payload = jwt.decode(token, options={"verify_signature": False})
            token_id = payload.get('jti')
            
            if token_id:
                self.redis_client.delete(f"token:{token_id}")
                logger.info(f"Token revoked: {token_id}")
                return True
                
            return False
            
        except Exception as e:
            logger.error(f"Token revocation failed: {str(e)}")
            return False
    
    def cleanup_expired_tokens(self) -> int:
        """
        Clean up expired tokens from Redis
        
        Returns:
            Number of tokens cleaned up
        """
        # Redis TTL handles expiration automatically
        # This is for additional cleanup if needed
        return 0


class OAuthManager:
    """
    OAuth 2.0 security manager for Google OAuth integration
    """
    
    def __init__(self):
        self.client_id = os.getenv('GOOGLE_CLIENT_ID')
        self.client_secret = os.getenv('GOOGLE_CLIENT_SECRET')
        self.redirect_uri = os.getenv('GOOGLE_REDIRECT_URI', 'http://localhost:5000/auth/callback')
        self.security_utils = SecurityUtils()
        
        if not self.client_id or not self.client_secret:
            logger.error("Google OAuth credentials not configured")
    
    def generate_state_parameter(self) -> str:
        """
        Generate secure state parameter for OAuth flow
        
        Returns:
            Secure state parameter
        """
        state = secrets.token_urlsafe(32)
        # Store state with short expiration
        self.security_utils.redis_client.setex(
            f"oauth_state:{state}",
            timedelta(minutes=10),
            'valid'
        )
        return state
    
    def validate_state_parameter(self, state: str) -> bool:
        """
        Validate OAuth state parameter
        
        Args:
            state: State parameter to validate
            
        Returns:
            Boolean indicating validity
        """
        if not state:
            return False
            
        state_key = f"oauth_state:{state}"
        if self.security_utils.redis_client.exists(state_key):
            self.security_utils.redis_client.delete(state_key)
            return True
            
        return False
    
    def secure_oauth_tokens(self, tokens: Dict[str, Any]) -> Dict[str, Any]:
        """
        Encrypt and secure OAuth tokens
        
        Args:
            tokens: Raw OAuth tokens
            
        Returns:
            Secured token data
        """
        try:
            secured_tokens = {}
            
            # Encrypt access token
            if 'access_token' in tokens:
                secured_tokens['access_token_encrypted'] = self.security_utils.encrypt_data(
                    tokens['access_token']
                )
            
            # Encrypt refresh token if present
            if 'refresh_token' in tokens:
                secured_tokens['refresh_token_encrypted'] = self.security_utils.encrypt_data(
                    tokens['refresh_token']
                )
            
            # Store other metadata
            secured_tokens.update({
                'expires_at': tokens.get('expires_at'),
                'token_type': tokens.get('token_type'),
                'scope': tokens.get('scope'),
                'secured_at': datetime.utcnow().isoformat()
            })
            
            return secured_tokens
            
        except Exception as e:
            logger.error(f"OAuth token securing failed: {str(e)}")
            raise SecurityException("Failed to secure OAuth tokens")
    
    def decrypt_oauth_tokens(self, secured_tokens: Dict[str, Any]) -> Dict[str, Any]:
        """
        Decrypt OAuth tokens for use
        
        Args:
            secured_tokens: Secured token data
            
        Returns:
            Decrypted tokens for API use
        """
        try:
            decrypted_tokens = {}
            
            # Decrypt access token
            if 'access_token_encrypted' in secured_tokens:
                decrypted_tokens['access_token'] = self.security_utils.decrypt_data(
                    secured_tokens['access_token_encrypted']
                )
            
            # Decrypt refresh token if present
            if 'refresh_token_encrypted' in secured_tokens:
                decrypted_tokens['refresh_token'] = self.security_utils.decrypt_data(
                    secured_tokens['refresh_token_encrypted']
                )
            
            # Add metadata
            decrypted_tokens.update({
                'expires_at': secured_tokens.get('expires_at'),
                'token_type': secured_tokens.get('token_type'),
                'scope': secured_tokens.get('scope')
            })
            
            return decrypted_tokens
            
        except Exception as e:
            logger.error(f"OAuth token decryption failed: {str(e)}")
            raise SecurityException("Failed to decrypt OAuth tokens")


class DataEncryption:
    """
    Advanced data encryption for sensitive user data
    """
    
    def __init__(self):
        self.security_utils = SecurityUtils()
    
    def encrypt_email_content(self, email_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Encrypt sensitive email content
        
        Args:
            email_data: Email data dictionary
            
        Returns:
            Encrypted email data
        """
        try:
            encrypted_data = email_data.copy()
            
            # Encrypt sensitive fields
            sensitive_fields = ['body', 'snippet', 'subject']
            
            for field in sensitive_fields:
                if field in encrypted_data and encrypted_data[field]:
                    encrypted_data[f'{field}_encrypted'] = self.security_utils.encrypt_data(
                        str(encrypted_data[field])
                    )
                    # Remove plaintext version
                    encrypted_data.pop(field, None)
            
            # Add encryption metadata
            encrypted_data['encryption_version'] = '1.0'
            encrypted_data['encrypted_at'] = datetime.utcnow().isoformat()
            
            return encrypted_data
            
        except Exception as e:
            logger.error(f"Email content encryption failed: {str(e)}")
            raise SecurityException("Failed to encrypt email content")
    
    def decrypt_email_content(self, encrypted_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Decrypt email content for display
        
        Args:
            encrypted_data: Encrypted email data
            
        Returns:
            Decrypted email data
        """
        try:
            decrypted_data = encrypted_data.copy()
            
            # Decrypt sensitive fields
            encrypted_fields = ['body_encrypted', 'snippet_encrypted', 'subject_encrypted']
            
            for encrypted_field in encrypted_fields:
                plain_field = encrypted_field.replace('_encrypted', '')
                if encrypted_field in decrypted_data and decrypted_data[encrypted_field]:
                    decrypted_data[plain_field] = self.security_utils.decrypt_data(
                        decrypted_data[encrypted_field]
                    )
                    # Remove encrypted version
                    decrypted_data.pop(encrypted_field, None)
            
            return decrypted_data
            
        except Exception as e:
            logger.error(f"Email content decryption failed: {str(e)}")
            raise SecurityException("Failed to decrypt email content")

class AuthException(Exception):
    """Custom exception for authentication and authorization errors."""
    def __init__(self, message="Authentication failed", status_code=401):
        super().__init__(message)
        self.message = message
        self.status_code = status_code

    def to_dict(self):
        return {"error": self.message, "status_code": self.status_code}


class SecurityException(Exception):
    """Custom security exception class"""
    pass


# Security decorators for route protection
def token_required(f):
    """
    Decorator to require valid JWT token for route access
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        
        # Get token from header
        auth_header = request.headers.get('Authorization')
        if auth_header and auth_header.startswith('Bearer '):
            token = auth_header.split(' ')[1]
        
        # Get token from cookies
        if not token:
            token = request.cookies.get('access_token')
        
        if not token:
            return jsonify({
                'error': 'Authentication required',
                'message': 'No valid token provided'
            }), 401
        
        try:
            security = SecurityUtils()
            current_user = security.validate_token(token)
            # Add user to request context
            request.current_user = current_user
        except SecurityException as e:
            return jsonify({
                'error': 'Authentication failed',
                'message': str(e)
            }), 401
        
        return f(*args, **kwargs)
    
    return decorated


def admin_required(f):
    """
    Decorator to require admin privileges
    """
    @wraps(f)
    @token_required
    def decorated(*args, **kwargs):
        if not hasattr(request, 'current_user'):
            return jsonify({'error': 'User context missing'}), 500
        
        user_role = request.current_user.get('role', 'user')
        if user_role != 'admin':
            return jsonify({
                'error': 'Insufficient permissions',
                'message': 'Admin access required'
            }), 403
        
        return f(*args, **kwargs)
    
    return decorated


# Utility functions
def generate_secure_password(length: int = 16) -> str:
    """
    Generate a secure random password
    
    Args:
        length: Password length
        
    Returns:
        Secure password string
    """
    alphabet = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!@#$%^&*"
    return ''.join(secrets.choice(alphabet) for _ in range(length))


def sanitize_user_input(input_string: str) -> str:
    """
    Basic input sanitization for security
    
    Args:
        input_string: Raw user input
        
    Returns:
        Sanitized input string
    """
    if not input_string:
        return ""
    
    # Remove potentially dangerous characters
    dangerous_chars = ['<', '>', 'script', 'javascript', 'onload']
    sanitized = input_string
    
    for char in dangerous_chars:
        sanitized = sanitized.replace(char, '')
    
    return sanitized.strip()


# Initialize security components
security_utils = SecurityUtils()
oauth_manager = OAuthManager()
data_encryption = DataEncryption()

logger.info("Security utilities initialized successfully")
