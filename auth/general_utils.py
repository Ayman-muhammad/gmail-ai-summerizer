"""
General Utilities for Gmail AI Summarizer

Core utility functions for date handling, validation, error management,
and common operations across the self-learning system.
"""

import re
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Any, Optional, Union, Callable, Tuple
from dataclasses import dataclass, asdict, is_dataclass
from enum import Enum
import hashlib
import uuid
import os
import asyncio
from contextlib import asynccontextmanager, contextmanager
import random
import string
import inspect
from functools import wraps
import time
import base64
from email.utils import parsedate_to_datetime
import dateutil.parser
from urllib.parse import urlparse, quote, unquote

logger = logging.getLogger(__name__)

class DateUtils:
    """
    Advanced date and time utilities for email processing and scheduling
    """
    
    @staticmethod
    def parse_email_date(date_string: str) -> Optional[datetime]:
        """
        Parse email date string with comprehensive format support
        
        Args:
            date_string: Email date header string
            
        Returns:
            Parsed datetime or None
        """
        if not date_string or not isinstance(date_string, str):
            return None
        
        try:
            # Try standard email format first
            return parsedate_to_datetime(date_string)
        except (ValueError, TypeError):
            pass
        
        try:
            # Try dateutil parser for non-standard formats
            return dateutil.parser.parse(date_string)
        except (ValueError, TypeError, dateutil.parser.ParserError):
            pass
        
        try:
            # Custom parsing for common email formats
            cleaned_date = date_string.strip()
            
            # Remove timezone abbreviations in parentheses
            cleaned_date = re.sub(r'\([^)]+\)', '', cleaned_date).strip()
            
            # Try various common formats
            formats = [
                '%a, %d %b %Y %H:%M:%S %z',
                '%d %b %Y %H:%M:%S %z',
                '%a, %d %b %Y %H:%M:%S',
                '%d %b %Y %H:%M:%S',
                '%Y-%m-%d %H:%M:%S%z',
                '%Y-%m-%dT%H:%M:%S%z'
            ]
            
            for fmt in formats:
                try:
                    return datetime.strptime(cleaned_date, fmt)
                except ValueError:
                    continue
            
            logger.warning(f"Failed to parse date: {date_string}")
            return None
            
        except Exception as e:
            logger.warning(f"Date parsing error for '{date_string}': {str(e)}")
            return None
    
    @staticmethod
    def is_recent_email(email_date: datetime, hours: int = 24) -> bool:
        """
        Check if email is within recent time window
        
        Args:
            email_date: Email datetime
            hours: Time window in hours
            
        Returns:
            Boolean indicating if email is recent
        """
        if not email_date:
            return False
        
        now = datetime.now(email_date.tzinfo) if email_date.tzinfo else datetime.now()
        time_diff = now - email_date
        
        return time_diff.total_seconds() <= (hours * 3600)
    
    @staticmethod
    def format_relative_time(target_date: datetime) -> str:
        """
        Format datetime as relative time string
        
        Args:
            target_date: Target datetime
            
        Returns:
            Relative time string
        """
        if not target_date:
            return "Unknown time"
        
        now = datetime.now(target_date.tzinfo) if target_date.tzinfo else datetime.now()
        diff = now - target_date
        
        if diff.total_seconds() < 60:
            return "Just now"
        elif diff.total_seconds() < 3600:
            minutes = int(diff.total_seconds() // 60)
            return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
        elif diff.total_seconds() < 86400:
            hours = int(diff.total_seconds() // 3600)
            return f"{hours} hour{'s' if hours != 1 else ''} ago"
        elif diff.total_seconds() < 604800:  # 7 days
            days = int(diff.total_seconds() // 86400)
            return f"{days} day{'s' if days != 1 else ''} ago"
        else:
            return target_date.strftime("%b %d, %Y")
    
    @staticmethod
    def get_time_bucket(timestamp: datetime, bucket_size: str = 'hour') -> str:
        """
        Group timestamps into buckets for analytics
        
        Args:
            timestamp: Input timestamp
            bucket_size: Bucket size ('hour', 'day', 'week', 'month')
            
        Returns:
            Bucket identifier string
        """
        if not timestamp:
            return "unknown"
        
        if bucket_size == 'hour':
            return timestamp.strftime("%Y-%m-%d %H:00")
        elif bucket_size == 'day':
            return timestamp.strftime("%Y-%m-%d")
        elif bucket_size == 'week':
            return timestamp.strftime("%Y-W%U")
        elif bucket_size == 'month':
            return timestamp.strftime("%Y-%m")
        else:
            return timestamp.strftime("%Y-%m-%d")
    
    @staticmethod
    def calculate_working_hours(start_time: datetime, end_time: datetime) -> float:
        """
        Calculate working hours between two timestamps (9 AM - 5 PM)
        
        Args:
            start_time: Start datetime
            end_time: End datetime
            
        Returns:
            Working hours as float
        """
        if not start_time or not end_time or start_time > end_time:
            return 0.0
        
        total_hours = 0.0
        current = start_time
        
        while current < end_time:
            # Check if current day is weekday (0-4 = Monday-Friday)
            if current.weekday() < 5:
                day_start = current.replace(hour=9, minute=0, second=0, microsecond=0)
                day_end = current.replace(hour=17, minute=0, second=0, microsecond=0)
                
                # Adjust for current time
                period_start = max(current, day_start)
                period_end = min(end_time, day_end)
                
                if period_start < period_end:
                    hours = (period_end - period_start).total_seconds() / 3600
                    total_hours += hours
            
            # Move to next day
            current = (current + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        
        return total_hours
    
    @staticmethod
    def is_working_hours(timestamp: datetime = None) -> bool:
        """
        Check if current time is within working hours (9 AM - 5 PM, Mon-Fri)
        
        Args:
            timestamp: Timestamp to check (default: now)
            
        Returns:
            Boolean indicating working hours
        """
        check_time = timestamp or datetime.now()
        
        # Check weekday (0-4 = Monday-Friday)
        if check_time.weekday() >= 5:
            return False
        
        # Check time (9 AM - 5 PM)
        hour = check_time.hour
        return 9 <= hour < 17

class ValidationUtils:
    """
    Comprehensive validation utilities for data integrity and security
    """
    
    # Common regex patterns
    EMAIL_REGEX = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')
    URL_REGEX = re.compile(r'^https?://[^\s/$.?#].[^\s]*$', re.IGNORECASE)
    PHONE_REGEX = re.compile(r'^\+?[\d\s\-\(\)]{10,}$')
    
    @staticmethod
    def validate_email(email: str) -> Tuple[bool, str]:
        """
        Validate email address with comprehensive checks
        
        Args:
            email: Email address to validate
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not email or not isinstance(email, str):
            return False, "Email must be a non-empty string"
        
        email = email.strip().lower()
        
        # Basic format validation
        if not ValidationUtils.EMAIL_REGEX.match(email):
            return False, "Invalid email format"
        
        # Length validation
        if len(email) > 254:  # RFC 5321 limit
            return False, "Email address too long"
        
        # Local part validation (before @)
        local_part = email.split('@')[0]
        if len(local_part) > 64:  # RFC 5321 limit
            return False, "Email local part too long"
        
        # Check for common disposable email domains
        disposable_domains = {
            'tempmail.com', 'guerrillamail.com', 'mailinator.com', 
            '10minutemail.com', 'throwaway.com', 'fakeinbox.com'
        }
        
        domain = email.split('@')[1]
        if domain in disposable_domains:
            return False, "Disposable email addresses are not allowed"
        
        return True, "Valid email"
    
    @staticmethod
    def validate_url(url: str) -> Tuple[bool, str]:
        """
        Validate URL with security considerations
        
        Args:
            url: URL to validate
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        if not url or not isinstance(url, str):
            return False, "URL must be a non-empty string"
        
        url = url.strip()
        
        # Basic format validation
        if not ValidationUtils.URL_REGEX.match(url):
            return False, "Invalid URL format"
        
        try:
            parsed = urlparse(url)
            
            # Scheme validation
            if parsed.scheme not in ['http', 'https']:
                return False, "URL must use HTTP or HTTPS protocol"
            
            # Domain validation
            if not parsed.netloc:
                return False, "URL must contain a domain"
            
            # Security: Check for suspicious patterns
            suspicious_patterns = [
                'javascript:',
                'data:',
                'vbscript:',
                'file:',
                'ftp:'
            ]
            
            if any(pattern in url.lower() for pattern in suspicious_patterns):
                return False, "URL contains suspicious content"
            
            return True, "Valid URL"
            
        except Exception as e:
            return False, f"URL validation error: {str(e)}"
    
    @staticmethod
    def sanitize_input(input_string: str, max_length: int = 1000) -> str:
        """
        Sanitize user input to prevent XSS and injection attacks
        
        Args:
            input_string: Input string to sanitize
            max_length: Maximum allowed length
            
        Returns:
            Sanitized string
        """
        if not input_string:
            return ""
        
        # Convert to string and trim
        sanitized = str(input_string).strip()
        
        # Length validation
        if len(sanitized) > max_length:
            sanitized = sanitized[:max_length]
        
        # Remove potentially dangerous characters and patterns
        dangerous_patterns = [
            r'<script.*?>.*?</script>',
            r'javascript:',
            r'on\w+\s*=',
            r'expression\s*\(',
            r'vbscript:',
            r'<iframe.*?>.*?</iframe>'
        ]
        
        for pattern in dangerous_patterns:
            sanitized = re.sub(pattern, '', sanitized, flags=re.IGNORECASE)
        
        # Escape HTML characters
        sanitized = (
            sanitized.replace('&', '&amp;')
            .replace('<', '&lt;')
            .replace('>', '&gt;')
            .replace('"', '&quot;')
            .replace("'", '&#x27;')
            .replace('/', '&#x2F;')
        )
        
        return sanitized
    
    @staticmethod
    def validate_json_schema(data: Any, schema: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """
        Validate data against JSON schema (simplified implementation)
        
        Args:
            data: Data to validate
            schema: Schema definition
            
        Returns:
            Tuple of (is_valid, error_messages)
        """
        errors = []
        
        if not isinstance(data, dict):
            errors.append("Data must be a dictionary")
            return False, errors
        
        # Check required fields
        required_fields = schema.get('required', [])
        for field in required_fields:
            if field not in data:
                errors.append(f"Missing required field: {field}")
        
        # Check field types
        properties = schema.get('properties', {})
        for field, value in data.items():
            if field in properties:
                field_schema = properties[field]
                expected_type = field_schema.get('type')
                
                if expected_type and not ValidationUtils._check_type(value, expected_type):
                    errors.append(f"Field '{field}' should be {expected_type}, got {type(value).__name__}")
                
                # Check enum values
                enum_values = field_schema.get('enum')
                if enum_values and value not in enum_values:
                    errors.append(f"Field '{field}' value '{value}' not in allowed values: {enum_values}")
                
                # Check string length
                if expected_type == 'string':
                    min_length = field_schema.get('minLength', 0)
                    max_length = field_schema.get('maxLength', float('inf'))
                    
                    if len(str(value)) < min_length:
                        errors.append(f"Field '{field}' too short (min {min_length} characters)")
                    if len(str(value)) > max_length:
                        errors.append(f"Field '{field}' too long (max {max_length} characters)")
        
        return len(errors) == 0, errors
    
    @staticmethod
    def _check_type(value: Any, expected_type: str) -> bool:
        """Check if value matches expected type"""
        type_mapping = {
            'string': str,
            'number': (int, float),
            'integer': int,
            'boolean': bool,
            'array': list,
            'object': dict,
            'null': type(None)
        }
        
        if expected_type not in type_mapping:
            return True  # Unknown type, skip validation
        
        expected = type_mapping[expected_type]
        
        if isinstance(expected, tuple):
            return isinstance(value, expected)
        else:
            return isinstance(value, expected)
    
    @staticmethod
    def is_strong_password(password: str) -> Tuple[bool, List[str]]:
        """
        Check password strength
        
        Args:
            password: Password to check
            
        Returns:
            Tuple of (is_strong, requirements_failed)
        """
        if not password:
            return False, ["Password cannot be empty"]
        
        requirements_failed = []
        
        # Length requirement
        if len(password) < 8:
            requirements_failed.append("At least 8 characters")
        
        # Complexity requirements
        if not re.search(r'[A-Z]', password):
            requirements_failed.append("At least one uppercase letter")
        
        if not re.search(r'[a-z]', password):
            requirements_failed.append("At least one lowercase letter")
        
        if not re.search(r'[0-9]', password):
            requirements_failed.append("At least one digit")
        
        if not re.search(r'[!@#$%^&*(),.?":{}|<>]', password):
            requirements_failed.append("At least one special character")
        
        # Common password check (simplified)
        common_passwords = {'password', '123456', 'qwerty', 'letmein', 'welcome'}
        if password.lower() in common_passwords:
            requirements_failed.append("Password is too common")
        
        return len(requirements_failed) == 0, requirements_failed

class ErrorHandler:
    """
    Advanced error handling and management utilities
    """
    
    @staticmethod
    @contextmanager
    def handle_errors(operation_name: str, raise_exception: bool = True, default_return = None):
        """
        Context manager for error handling with logging
        
        Args:
            operation_name: Name of the operation for logging
            raise_exception: Whether to re-raise exceptions
            default_return: Default value to return on error
        """
        try:
            yield
        except Exception as e:
            logger.error(f"Error in {operation_name}: {str(e)}", exc_info=True)
            
            if raise_exception:
                raise
            else:
                return default_return
    
    @staticmethod
    async def handle_async_errors(operation_name: str, raise_exception: bool = True, default_return = None):
        """
        Async context manager for error handling
        
        Args:
            operation_name: Name of the operation for logging
            raise_exception: Whether to re-raise exceptions
            default_return: Default value to return on error
        """
        try:
            yield
        except Exception as e:
            logger.error(f"Error in async {operation_name}: {str(e)}", exc_info=True)
            
            if raise_exception:
                raise
            else:
                return 
    
    @staticmethod
    def retry_on_failure(max_retries: int = 3, delay: float = 1.0, backoff: float = 2.0,
                        exceptions: tuple = (Exception,)):
        """
        Decorator for retrying failed operations with exponential backoff
        
        Args:
            max_retries: Maximum number of retry attempts
            delay: Initial delay between retries in seconds
            backoff: Backoff multiplier
            exceptions: Tuple of exceptions to catch and retry
        """
        def decorator(func):
            @wraps(func)
            def wrapper(*args, **kwargs):
                last_exception = None
                current_delay = delay
                
                for attempt in range(max_retries + 1):
                    try:
                        return func(*args, **kwargs)
                    except exceptions as e:
                        last_exception = e
                        
                        if attempt == max_retries:
                            logger.error(f"Operation failed after {max_retries} retries: {str(e)}")
                            raise
                        
                        logger.warning(
                            f"Attempt {attempt + 1}/{max_retries} failed for {func.__name__}: {str(e)}. "
                            f"Retrying in {current_delay}s..."
                        )
                        
                        time.sleep(current_delay)
                        current_delay *= backoff
                
                raise last_exception
            
            @wraps(func)
            async def async_wrapper(*args, **kwargs):
                last_exception = None
                current_delay = delay
                
                for attempt in range(max_retries + 1):
                    try:
                        return await func(*args, **kwargs)
                    except exceptions as e:
                        last_exception = e
                        
                        if attempt == max_retries:
                            logger.error(f"Async operation failed after {max_retries} retries: {str(e)}")
                            raise
                        
                        logger.warning(
                            f"Async attempt {attempt + 1}/{max_retries} failed for {func.__name__}: {str(e)}. "
                            f"Retrying in {current_delay}s..."
                        )
                        
                        await asyncio.sleep(current_delay)
                        current_delay *= backoff
                
                raise last_exception
            
            if asyncio.iscoroutinefunction(func):
                return async_wrapper
            else:
                return wrapper
        
        return decorator
    
    @staticmethod
    def create_error_response(error_message: str, error_code: str = None, 
                            details: Dict[str, Any] = None, http_status: int = 500) -> Dict[str, Any]:
        """
        Create standardized error response
        
        Args:
            error_message: Human-readable error message
            error_code: Machine-readable error code
            details: Additional error details
            http_status: HTTP status code
            
        Returns:
            Standardized error response
        """
        error_id = str(uuid.uuid4())
        
        response = {
            'error': {
                'id': error_id,
                'message': error_message,
                'code': error_code or 'INTERNAL_ERROR',
                'timestamp': datetime.now().isoformat(),
                'details': details or {}
            },
            'success': False
        }
        
        logger.error(f"Error {error_id}: {error_message} (Code: {error_code})")
        
        return response
    
    @staticmethod
    def log_performance_issue(operation_name: str, duration: float, threshold: float = 5.0):
        """
        Log performance issues when operations exceed threshold
        
        Args:
            operation_name: Name of the operation
            duration: Operation duration in seconds
            threshold: Threshold for considering it a performance issue
        """
        if duration > threshold:
            logger.warning(
                f"Performance issue detected: {operation_name} took {duration:.2f}s "
                f"(threshold: {threshold}s)"
            )

class DataUtils:
    """
    Data transformation and utility functions
    """
    
    @staticmethod
    def generate_id(prefix: str = "id") -> str:
        """
        Generate unique identifier
        
        Args:
            prefix: Prefix for the ID
            
        Returns:
            Unique identifier string
        """
        unique_part = hashlib.md5(str(uuid.uuid4()).encode()).hexdigest()[:12]
        return f"{prefix}_{unique_part}"
    
    @staticmethod
    def deep_merge_dicts(dict1: Dict, dict2: Dict) -> Dict:
        """
        Deep merge two dictionaries
        
        Args:
            dict1: First dictionary
            dict2: Second dictionary
            
        Returns:
            Merged dictionary
        """
        result = dict1.copy()
        
        for key, value in dict2.items():
            if (key in result and isinstance(result[key], dict) 
                and isinstance(value, dict)):
                result[key] = DataUtils.deep_merge_dicts(result[key], value)
            else:
                result[key] = value
        
        return result
    
    @staticmethod
    def filter_dict(data: Dict[str, Any], allowed_keys: List[str]) -> Dict[str, Any]:
        """
        Filter dictionary to only include allowed keys
        
        Args:
            data: Input dictionary
            allowed_keys: List of keys to include
            
        Returns:
            Filtered dictionary
        """
        return {k: v for k, v in data.items() if k in allowed_keys}
    
    @staticmethod
    def flatten_dict(data: Dict[str, Any], separator: str = '.', prefix: str = '') -> Dict[str, Any]:
        """
        Flatten nested dictionary
        
        Args:
            data: Input dictionary
            separator: Key separator
            prefix: Current key prefix
            
        Returns:
            Flattened dictionary
        """
        items = []
        
        for key, value in data.items():
            new_key = f"{prefix}{separator}{key}" if prefix else key
            
            if isinstance(value, dict):
                items.extend(DataUtils.flatten_dict(value, separator, new_key).items())
            else:
                items.append((new_key, value))
        
        return dict(items)
    
    @staticmethod
    def chunk_list(data: List[Any], chunk_size: int) -> List[List[Any]]:
        """
        Split list into chunks of specified size
        
        Args:
            data: Input list
            chunk_size: Size of each chunk
            
        Returns:
            List of chunks
        """
        return [data[i:i + chunk_size] for i in range(0, len(data), chunk_size)]
    
    @staticmethod
    def safe_json_serialize(obj: Any) -> str:
        """
        Safely serialize object to JSON with error handling
        
        Args:
            obj: Object to serialize
            
        Returns:
            JSON string
        """
        def default_serializer(o):
            if is_dataclass(o):
                return asdict(o)
            elif isinstance(o, (datetime, date)):
                return o.isoformat()
            elif isinstance(o, Enum):
                return o.value
            elif hasattr(o, '__dict__'):
                return o.__dict__
            else:
                return str(o)
        
        try:
            return json.dumps(obj, default=default_serializer, ensure_ascii=False)
        except (TypeError, ValueError) as e:
            logger.warning(f"JSON serialization failed: {str(e)}")
            return json.dumps({"error": "Serialization failed", "original_type": type(obj).__name__})
    
    @staticmethod
    def calculate_hash(data: Any, algorithm: str = 'md5') -> str:
        """
        Calculate hash of data
        
        Args:
            data: Data to hash
            algorithm: Hash algorithm ('md5', 'sha1', 'sha256')
            
        Returns:
            Hash string
        """
        if isinstance(data, (dict, list)):
            data = DataUtils.safe_json_serialize(data)
        
        data_str = str(data).encode('utf-8')
        
        if algorithm == 'md5':
            return hashlib.md5(data_str).hexdigest()
        elif algorithm == 'sha1':
            return hashlib.sha1(data_str).hexdigest()
        elif algorithm == 'sha256':
            return hashlib.sha256(data_str).hexdigest()
        else:
            raise ValueError(f"Unsupported hash algorithm: {algorithm}")

class StringUtils:
    """
    String manipulation and text processing utilities
    """
    
    @staticmethod
    def truncate_text(text: str, max_length: int, ellipsis: str = "...") -> str:
        """
        Truncate text to maximum length with ellipsis
        
        Args:
            text: Input text
            max_length: Maximum length
            ellipsis: Ellipsis string to append
            
        Returns:
            Truncated text
        """
        if not text or len(text) <= max_length:
            return text
        
        if max_length <= len(ellipsis):
            return ellipsis[:max_length]
        
        return text[:max_length - len(ellipsis)] + ellipsis
    
    @staticmethod
    def generate_random_string(length: int = 8, include_symbols: bool = False) -> str:
        """
        Generate random string
        
        Args:
            length: Length of string
            include_symbols: Whether to include symbols
            
        Returns:
            Random string
        """
        characters = string.ascii_letters + string.digits
        if include_symbols:
            characters += string.punctuation
        
        return ''.join(random.choice(characters) for _ in range(length))
    
    @staticmethod
    def slugify(text: str) -> str:
        """
        Convert text to URL-friendly slug
        
        Args:
            text: Input text
            
        Returns:
            URL-friendly slug
        """
        if not text:
            return ""
        
        # Convert to lowercase
        text = text.lower()
        
        # Replace spaces and special characters
        text = re.sub(r'[^\w\s-]', '', text)
        text = re.sub(r'[-\s]+', '-', text)
        
        # Remove leading/trailing hyphens
        text = text.strip('-')
        
        return text
    
    @staticmethod
    def extract_domain(email: str) -> str:
        """
        Extract domain from email address
        
        Args:
            email: Email address
            
        Returns:
            Domain name
        """
        if not email or '@' not in email:
            return ""
        
        return email.split('@')[1].lower()
    
    @staticmethod
    def normalize_whitespace(text: str) -> str:
        """
        Normalize whitespace in text
        
        Args:
            text: Input text
            
        Returns:
            Text with normalized whitespace
        """
        if not text:
            return ""
        
        # Replace multiple spaces with single space
        text = re.sub(r'\s+', ' ', text)
        
        # Remove leading/trailing whitespace
        text = text.strip()
        
        return text

# Initialize utility instances
date_utils = DateUtils()
validation_utils = ValidationUtils()
error_handler = ErrorHandler()
data_utils = DataUtils()
string_utils = StringUtils()

logger.info("General utilities initialized successfully")
