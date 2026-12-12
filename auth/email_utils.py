"""
Email Utilities for Gmail AI Summarizer

Advanced email processing, parsing, and content extraction utilities.
Supports the self-learning system with intelligent email analysis.
"""

import re
import email
from email import policy
from email.parser import BytesParser
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
import logging
from bs4 import BeautifulSoup
import quopri
import base64
from urllib.parse import urlparse
import chardet

logger = logging.getLogger(__name__)

class EmailParser:
    """
    Advanced email parser with support for multiple formats and encodings
    """
    
    def __init__(self):
        self.supported_content_types = [
            'text/plain',
            'text/html',
            'multipart/alternative',
            'multipart/mixed',
            'multipart/related'
        ]
    
    def parse_email_raw(self, raw_email: bytes) -> Dict[str, Any]:
        """
        Parse raw email bytes into structured data
        
        Args:
            raw_email: Raw email bytes from Gmail API
            
        Returns:
            Structured email data
        """
        try:
            # Parse email using standard library
            msg = BytesParser(policy=policy.default).parsebytes(raw_email)
            
            # Extract basic headers
            email_data = {
                'message_id': msg.get('Message-ID', '').strip(),
                'subject': self._decode_header(msg.get('Subject', '')),
                'from': self._parse_email_address(msg.get('From', '')),
                'to': self._parse_email_list(msg.get('To', '')),
                'cc': self._parse_email_list(msg.get('Cc', '')),
                'bcc': self._parse_email_list(msg.get('Bcc', '')),
                'date': self._parse_date(msg.get('Date')),
                'in_reply_to': msg.get('In-Reply-To', '').strip(),
                'references': self._parse_references(msg.get('References', '')),
                'labels': self._extract_labels(msg),
                'priority': self._detect_priority(msg),
                'attachments': [],
                'body_text': '',
                'body_html': '',
                'snippet': '',
                'content_type': msg.get_content_type()
            }
            
            # Extract body content and attachments
            self._extract_content(msg, email_data)
            
            # Generate snippet
            email_data['snippet'] = self._generate_snippet(email_data)
            
            # Extract metadata
            email_data.update(self._extract_metadata(msg))
            
            logger.debug(f"Parsed email: {email_data['message_id']}")
            return email_data
            
        except Exception as e:
            logger.error(f"Email parsing failed: {str(e)}")
            raise EmailParseException(f"Failed to parse email: {str(e)}")
    
    def _decode_header(self, header: str) -> str:
        """Decode email headers with potential encoding"""
        try:
            if not header:
                return ""
            
            decoded_parts = []
            for part, encoding in email.header.decode_header(header):
                if isinstance(part, bytes):
                    if encoding:
                        try:
                            decoded_parts.append(part.decode(encoding))
                        except (UnicodeDecodeError, LookupError):
                            decoded_parts.append(part.decode('utf-8', errors='replace'))
                    else:
                        # Try to detect encoding
                        try:
                            detected = chardet.detect(part)
                            encoding = detected.get('encoding', 'utf-8')
                            decoded_parts.append(part.decode(encoding, errors='replace'))
                        except:
                            decoded_parts.append(part.decode('utf-8', errors='replace'))
                else:
                    decoded_parts.append(part)
            
            return ''.join(decoded_parts)
            
        except Exception as e:
            logger.warning(f"Header decoding failed: {str(e)}")
            return str(header)
    
    def _parse_email_address(self, address_str: str) -> Dict[str, str]:
        """Parse email address string into name and email"""
        try:
            if not address_str:
                return {'name': '', 'email': ''}
            
            # Parse using email.utils
            name, email_addr = email.utils.parseaddr(address_str)
            
            return {
                'name': name.strip() if name else '',
                'email': email_addr.lower().strip() if email_addr else ''
            }
        except Exception:
            return {'name': '', 'email': address_str.strip()}
    
    def _parse_email_list(self, addresses_str: str) -> List[Dict[str, str]]:
        """Parse list of email addresses"""
        try:
            if not addresses_str:
                return []
            
            addresses = email.utils.getaddresses([addresses_str])
            return [
                {'name': name.strip(), 'email': email.lower().strip()}
                for name, email in addresses
                if email.strip()
            ]
        except Exception:
            return []
    
    def _parse_date(self, date_str: str) -> Optional[datetime]:
        """Parse email date string"""
        try:
            if not date_str:
                return None
            
            # Try multiple date formats
            date_tuple = email.utils.parsedate_tz(date_str)
            if date_tuple:
                timestamp = email.utils.mktime_tz(date_tuple)
                return datetime.fromtimestamp(timestamp)
            
            return None
        except Exception:
            return None
    
    def _parse_references(self, references_str: str) -> List[str]:
        """Parse references header into message IDs"""
        try:
            if not references_str:
                return []
            
            return [ref.strip() for ref in references_str.split() if ref.strip()]
        except Exception:
            return []
    
    def _extract_labels(self, msg) -> List[str]:
        """Extract labels and flags from email"""
        labels = []
        
        # Check importance headers
        importance = msg.get('Importance', '').lower()
        if importance in ['high', 'low']:
            labels.append(f'importance_{importance}')
        
        # Check priority headers
        priority = msg.get('Priority', '').lower()
        if priority in ['high', 'low', 'normal']:
            labels.append(f'priority_{priority}')
        
        # Check for auto-generated emails
        auto_submitted = msg.get('Auto-Submitted', '').lower()
        if auto_submitted and auto_submitted != 'no':
            labels.append('auto_generated')
        
        # Check for list emails
        list_id = msg.get('List-ID')
        if list_id:
            labels.append('mailing_list')
        
        # Check for precedence (often used for newsletters)
        precedence = msg.get('Precedence', '').lower()
        if precedence in ['bulk', 'list', 'junk']:
            labels.append('bulk_email')
        
        return labels
    
    def _detect_priority(self, msg) -> str:
        """Detect email priority based on headers and content"""
        importance = msg.get('Importance', '').lower()
        priority = msg.get('Priority', '').lower()
        
        if importance == 'high' or priority == 'high':
            return 'high'
        elif importance == 'low' or priority == 'low':
            return 'low'
        
        # Check for urgent keywords in subject
        subject = msg.get('Subject', '').lower()
        urgent_keywords = ['urgent', 'asap', 'important', 'action required', 'critical']
        if any(keyword in subject for keyword in urgent_keywords):
            return 'high'
        
        return 'normal'
    
    def _extract_content(self, msg, email_data: Dict[str, Any]) -> None:
        """Extract body content and attachments from email"""
        try:
            if msg.is_multipart():
                self._process_multipart(msg, email_data)
            else:
                self._process_single_part(msg, email_data)
                
        except Exception as e:
            logger.error(f"Content extraction failed: {str(e)}")
            raise EmailParseException("Failed to extract email content")
    
    def _process_multipart(self, msg, email_data: Dict[str, Any]) -> None:
        """Process multipart email"""
        for part in msg.iter_parts():
            content_type = part.get_content_type()
            content_disposition = part.get('Content-Disposition', '')
            
            if 'attachment' in content_disposition:
                self._process_attachment(part, email_data)
            elif content_type == 'text/plain':
                email_data['body_text'] = self._decode_part_content(part)
            elif content_type == 'text/html':
                email_data['body_html'] = self._decode_part_content(part)
            elif part.is_multipart():
                self._process_multipart(part, email_data)
    
    def _process_single_part(self, msg, email_data: Dict[str, Any]) -> None:
        """Process single part email"""
        content_type = msg.get_content_type()
        
        if content_type == 'text/plain':
            email_data['body_text'] = self._decode_part_content(msg)
        elif content_type == 'text/html':
            email_data['body_html'] = self._decode_part_content(msg)
        else:
            # Treat as attachment if not text
            self._process_attachment(msg, email_data)
    
    def _process_attachment(self, part, email_data: Dict[str, Any]) -> None:
        """Process email attachment"""
        try:
            filename = part.get_filename()
            if not filename:
                filename = f"attachment_{len(email_data['attachments']) + 1}"
            
            filename = self._decode_header(filename)
            
            attachment = {
                'filename': filename,
                'content_type': part.get_content_type(),
                'size': len(part.get_payload(decode=True) or b''),
                'content_id': part.get('Content-ID', '').strip('<>')
            }
            
            email_data['attachments'].append(attachment)
            
        except Exception as e:
            logger.warning(f"Attachment processing failed: {str(e)}")
    
    def _decode_part_content(self, part) -> str:
        """Decode email part content with proper encoding"""
        try:
            payload = part.get_payload(decode=True)
            if not payload:
                return ""
            
            # Get charset
            charset = part.get_content_charset() or 'utf-8'
            
            # Handle quoted-printable encoding
            if part.get('Content-Transfer-Encoding', '').lower() == 'quoted-printable':
                try:
                    decoded = quopri.decodestring(payload)
                    return decoded.decode(charset, errors='replace')
                except:
                    pass
            
            # Handle base64 encoding
            if part.get('Content-Transfer-Encoding', '').lower() == 'base64':
                try:
                    decoded = base64.b64decode(payload)
                    return decoded.decode(charset, errors='replace')
                except:
                    pass
            
            # Default decoding
            try:
                return payload.decode(charset, errors='replace')
            except (UnicodeDecodeError, LookupError):
                # Fallback to UTF-8 with replacement
                return payload.decode('utf-8', errors='replace')
                
        except Exception as e:
            logger.warning(f"Content decoding failed: {str(e)}")
            return ""
    
    def _generate_snippet(self, email_data: Dict[str, Any]) -> str:
        """Generate email snippet from content"""
        try:
            # Prefer plain text, fall back to HTML
            content = email_data['body_text'] or self._html_to_text(email_data['body_html'])
            
            if not content:
                return email_data['subject'][:100] + '...' if len(email_data['subject']) > 100 else email_data['subject']
            
            # Clean and truncate
            content = self._clean_text(content)
            snippet = content[:150].strip()
            
            if len(content) > 150:
                snippet += '...'
            
            return snippet
            
        except Exception as e:
            logger.warning(f"Snippet generation failed: {str(e)}")
            return email_data.get('subject', '')[:100] + '...'
    
    def _html_to_text(self, html_content: str) -> str:
        """Convert HTML email content to plain text"""
        try:
            if not html_content:
                return ""
            
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # Remove script and style elements
            for script in soup(["script", "style"]):
                script.decompose()
            
            # Get text and clean it
            text = soup.get_text()
            lines = (line.strip() for line in text.splitlines())
            chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
            text = ' '.join(chunk for chunk in chunks if chunk)
            
            return text
            
        except Exception:
            return html_content  # Return original if conversion fails
    
    def _clean_text(self, text: str) -> str:
        """Clean and normalize text content"""
        if not text:
            return ""
        
        # Remove excessive whitespace
        text = re.sub(r'\s+', ' ', text)
        
        # Remove common email headers and footers
        patterns = [
            r'On\s+.+?wrote:',  # "On [date] [person] wrote:"
            r'From:\s+.+?[\r\n]',  # "From: sender"
            r'Sent:\s+.+?[\r\n]',  # "Sent: date"
            r'To:\s+.+?[\r\n]',  # "To: recipient"
            r'Subject:\s+.+?[\r\n]',  # "Subject: subject"
        ]
        
        for pattern in patterns:
            text = re.sub(pattern, '', text, flags=re.IGNORECASE | re.DOTALL)
        
        return text.strip()
    
    def _extract_metadata(self, msg) -> Dict[str, Any]:
        """Extract additional metadata from email"""
        metadata = {}
        
        # Extract headers for analysis
        headers_to_extract = [
            'X-Mailer', 'User-Agent', 'X-Priority', 'X-MS-Has-Attach',
            'X-MS-TNEF-Correlator', 'List-ID', 'List-Unsubscribe'
        ]
        
        for header in headers_to_extract:
            value = msg.get(header)
            if value:
                metadata[f'header_{header.lower()}'] = value
        
        # Detect email client
        mailer = msg.get('X-Mailer') or msg.get('User-Agent')
        if mailer:
            metadata['detected_mailer'] = mailer
        
        # Check for tracking pixels
        html_content = ""
        if msg.get_content_type() == 'text/html':
            html_content = self._decode_part_content(msg)
        elif msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == 'text/html':
                    html_content = self._decode_part_content(part)
                    break
        
        if html_content and self._has_tracking_pixels(html_content):
            metadata['has_tracking'] = True
        
        return metadata
    
    def _has_tracking_pixels(self, html_content: str) -> bool:
        """Detect tracking pixels in HTML content"""
        try:
            soup = BeautifulSoup(html_content, 'html.parser')
            imgs = soup.find_all('img', src=True)
            
            for img in imgs:
                src = img['src']
                if src and any(indicator in src.lower() for indicator in ['track', 'pixel', 'beacon', 'open?']):
                    return True
            
            return False
        except Exception:
            return False


class ContentCleaner:
    """
    Advanced content cleaning and normalization for email processing
    """
    
    def __init__(self):
        self.unsubscribe_patterns = [
            r'unsubscribe\s*(?:here|link|below)',
            r'click\s*(?:here|below)\s*to\s*unsubscribe',
            r'to\s*unsubscribe',
            r'manage\s*your\s*subscription',
            r'email\s*preferences'
        ]
        
        self.signature_patterns = [
            r'^\s*--+\s*$',
            r'^\s*_{2,}\s*$',
            r'^\s*sent\s*from\s*my\s*',
            r'^\s*regards,?\s*$',
            r'^\s*thanks,?\s*$',
            r'^\s*cheers,?\s*$',
            r'^\s*best,?\s*$'
        ]
    
    def clean_email_body(self, body: str, content_type: str = 'text/plain') -> str:
        """
        Clean email body by removing signatures, disclaimers, etc.
        
        Args:
            body: Raw email body content
            content_type: Content type (text/plain or text/html)
            
        Returns:
            Cleaned email body
        """
        if not body:
            return ""
        
        try:
            if content_type == 'text/html':
                body = self._clean_html_body(body)
            else:
                body = self._clean_plain_text_body(body)
            
            return body.strip()
            
        except Exception as e:
            logger.warning(f"Content cleaning failed: {str(e)}")
            return body
    
    def _clean_html_body(self, html_body: str) -> str:
        """Clean HTML email body"""
        try:
            soup = BeautifulSoup(html_body, 'html.parser')
            
            # Remove common footer elements
            footer_selectors = [
                '.footer', '#footer', '.signature', '.disclaimer',
                '.unsubscribe', '.mailing', '[class*="footer"]',
                '[id*="footer"]', '[class*="signature"]'
            ]
            
            for selector in footer_selectors:
                for element in soup.select(selector):
                    element.decompose()
            
            # Remove elements with unsubscribe text
            for element in soup.find_all(text=re.compile('|'.join(self.unsubscribe_patterns), re.IGNORECASE)):
                parent = element.parent
                if parent:
                    parent.decompose()
            
            # Convert back to text
            text = soup.get_text()
            return self._clean_plain_text_body(text)
            
        except Exception:
            return html_body
    
    def _clean_plain_text_body(self, text_body: str) -> str:
        """Clean plain text email body"""
        try:
            lines = text_body.split('\n')
            cleaned_lines = []
            in_signature = False
            
            for line in lines:
                line = line.rstrip()
                
                # Check if we've entered signature/footer section
                if not in_signature:
                    for pattern in self.signature_patterns:
                        if re.search(pattern, line, re.IGNORECASE):
                            in_signature = True
                            break
                
                # Skip signature lines and unsubscribe sections
                if in_signature or any(re.search(pattern, line, re.IGNORECASE) for pattern in self.unsubscribe_patterns):
                    continue
                
                cleaned_lines.append(line)
            
            # Join lines and clean up
            cleaned_text = '\n'.join(cleaned_lines)
            cleaned_text = re.sub(r'\n\s*\n\s*\n+', '\n\n', cleaned_text)  # Reduce multiple newlines
            cleaned_text = re.sub(r'^\s+|\s+$', '', cleaned_text, flags=re.MULTILINE)  # Trim lines
            
            return cleaned_text
            
        except Exception:
            return text_body
    
    def extract_quoted_text(self, body: str) -> Tuple[str, str]:
        """
        Separate quoted/replied text from original message
        
        Args:
            body: Email body content
            
        Returns:
            Tuple of (original_content, quoted_content)
        """
        try:
            lines = body.split('\n')
            original_lines = []
            quoted_lines = []
            in_quoted_section = False
            
            quote_indicators = [
                r'^\s*On\s+.+?wrote:\s*$',
                r'^\s*From:\s*.+?$',
                r'^\s*Sent:\s*.+?$',
                r'^\s*To:\s*.+?$',
                r'^\s*Subject:\s*.+?$',
                r'^\s*>\s+',
                r'^\s*\|',
                r'^\s*-+\s*original\s*message\s*-+\s*$'
            ]
            
            for line in lines:
                # Check if this line starts a quoted section
                if not in_quoted_section:
                    for pattern in quote_indicators:
                        if re.search(pattern, line, re.IGNORECASE):
                            in_quoted_section = True
                            break
                
                if in_quoted_section:
                    quoted_lines.append(line)
                else:
                    original_lines.append(line)
            
            original_content = '\n'.join(original_lines).strip()
            quoted_content = '\n'.join(quoted_lines).strip()
            
            return original_content, quoted_content
            
        except Exception as e:
            logger.warning(f"Quoted text extraction failed: {str(e)}")
            return body, ""


class TextProcessor:
    """
    Advanced text processing for email content analysis
    """
    
    def __init__(self):
        self.sentence_endings = r'[.!?]+[\s\n]'
    
    def extract_key_phrases(self, text: str, max_phrases: int = 10) -> List[str]:
        """
        Extract key phrases from email content
        
        Args:
            text: Input text
            max_phrases: Maximum number of phrases to extract
            
        Returns:
            List of key phrases
        """
        try:
            if not text:
                return []
            
            # Simple extraction based on sentence structure
            sentences = self._split_sentences(text)
            phrases = []
            
            for sentence in sentences:
                # Extract noun phrases (simplified)
                words = sentence.split()
                if len(words) >= 3:  # Only consider meaningful sentences
                    # Simple approach: take important looking sequences
                    important_words = [word for word in words if self._is_important_word(word)]
                    if len(important_words) >= 2:
                        phrases.append(' '.join(important_words[:4]))  # Limit phrase length
            
            # Remove duplicates and return top phrases
            unique_phrases = list(set(phrases))
            return unique_phrases[:max_phrases]
            
        except Exception as e:
            logger.warning(f"Key phrase extraction failed: {str(e)}")
            return []
    
    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences"""
        try:
            sentences = re.split(self.sentence_endings, text)
            return [s.strip() for s in sentences if s.strip()]
        except Exception:
            return [text]
    
    def _is_important_word(self, word: str) -> bool:
        """Check if word is likely important for key phrases"""
        if len(word) <= 2:
            return False
        
        stop_words = {'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'by'}
        if word.lower() in stop_words:
            return False
        
        # Check if it looks like a meaningful word (simplified)
        return bool(re.match(r'^[a-zA-Z]+$', word))
    
    def calculate_readability_score(self, text: str) -> float:
        """
        Calculate simple readability score for email content
        
        Args:
            text: Input text
            
        Returns:
            Readability score (0-1, higher is more readable)
        """
        try:
            if not text:
                return 0.0
            
            words = text.split()
            sentences = self._split_sentences(text)
            
            if not words or not sentences:
                return 0.0
            
            # Simple metrics
            avg_sentence_length = len(words) / len(sentences)
            avg_word_length = sum(len(word) for word in words) / len(words)
            
            # Normalize scores (these are rough estimates)
            sentence_score = max(0, 1 - (avg_sentence_length - 10) / 50)  # Ideal ~10-20 words
            word_score = max(0, 1 - (avg_word_length - 5) / 10)  # Ideal ~5 characters
            
            # Combine scores
            readability = (sentence_score + word_score) / 2
            
            return min(1.0, max(0.0, readability))
            
        except Exception:
            return 0.5  # Default score
    
    def detect_language(self, text: str) -> str:
        """
        Simple language detection for email content
        
        Args:
            text: Input text
            
        Returns:
            Detected language code
        """
        try:
            if not text:
                return 'unknown'
            
            # Simple character-based detection
            text_lower = text.lower()
            
            # Common English words
            english_words = {'the', 'be', 'to', 'of', 'and', 'a', 'in', 'that', 'have', 'i'}
            english_count = sum(1 for word in text_lower.split() if word in english_words)
            
            # If we find several English words, assume English
            if english_count >= 3:
                return 'en'
            
            # Could be extended with more sophisticated detection
            return 'unknown'
            
        except Exception:
            return 'unknown'


class EmailParseException(Exception):
    """Custom exception for email parsing errors"""
    pass


# Utility functions
def extract_email_domain(email_address: str) -> str:
    """Extract domain from email address"""
    try:
        if '@' in email_address:
            return email_address.split('@')[1].lower()
        return ''
    except Exception:
        return ''

def is_internal_email(sender_domain: str, user_domains: List[str]) -> bool:
    """Check if email is from internal domain"""
    try:
        sender_domain = sender_domain.lower()
        user_domains = [domain.lower() for domain in user_domains]
        return sender_domain in user_domains
    except Exception:
        return False

def normalize_email_address(email_str: str) -> str:
    """Normalize email address format"""
    try:
        return email_str.strip().lower()
    except Exception:
        return email_str


# Initialize components
email_parser = EmailParser()
content_cleaner = ContentCleaner()
text_processor = TextProcessor()

logger.info("Email utilities initialized successfully")
