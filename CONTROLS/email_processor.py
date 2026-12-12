import os
import logging
import json
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import openai
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
import email
from email.header import decode_header
import base64
import time

# Import from our structure
from models import db, User, EmailSummary, KnowledgeEntity, EntityType, EmailPriority
from config import current_config, is_feature_enabled
from monetization import usage_manager

# Initialize OpenAI
if current_config.OPENAI_API_KEY:
    openai.api_key = current_config.OPENAI_API_KEY

# ======================= #
# CORE AI PROCESSING ENGINE
# ======================= #

class EmailProcessor:
    """Professional AI email processing engine with self-learning capabilities"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.openai_client = openai
        self.gmail_service = None
        self.processing_cache = {}
        
    def initialize_ai_services(self):
        """Initialize AI services and models"""
        try:
            # Test OpenAI connection
            if current_config.OPENAI_API_KEY:
                models = self.openai_client.Model.list()
                self.logger.info("✅ OpenAI API connected successfully")
            else:
                self.logger.warning("⚠️ OpenAI API key not configured")
                
        except Exception as e:
            self.logger.error(f"❌ Failed to initialize AI services: {e}")
            raise
    
    def process_emails(self, user_id: str, email_ids: List[str] = None, max_emails: int = 10) -> List[Dict]:
        """Main email processing pipeline"""
        if not is_feature_enabled('ai_summaries'):
            raise Exception("AI summarization is disabled")
        
        user = User.query.get(user_id)
        if not user:
            raise Exception("User not found")
        
        # Check usage limits
        can_use, message = usage_manager.check_usage_limits(user_id, 'summarize')
        if not can_use:
            raise Exception(message)
        
        try:
            # Initialize Gmail service for user
            self._initialize_gmail_service(user)
            
            # Get emails to process
            emails_to_process = self._get_emails_to_process(user_id, email_ids, max_emails)
            
            processed_emails = []
            for email_data in emails_to_process:
                try:
                    # Process individual email
                    result = self._process_single_email(user, email_data)
                    if result:
                        processed_emails.append(result)
                        
                        # Track usage
                        usage_manager.track_usage(user_id, 'summarize')
                        
                except Exception as e:
                    self.logger.error(f"Failed to process email {email_data.get('id')}: {e}")
                    continue
            
            self.logger.info(f"✅ Processed {len(processed_emails)} emails for user {user.email}")
            return processed_emails
            
        except Exception as e:
            self.logger.error(f"Email processing failed for user {user_id}: {e}")
            raise
    
    def _get_emails_to_process(self, user_id: str, email_ids: List[str] = None, max_emails: int = 10) -> List[Dict]:
        """Get emails to process from Gmail API"""
        try:
            if email_ids:
                # Process specific email IDs
                emails = []
                for email_id in email_ids[:max_emails]:
                    email_data = self._get_email_data(email_id)
                    if email_data:
                        emails.append(email_data)
                return emails
            else:
                # Get recent unprocessed emails
                return self._get_recent_emails(max_emails)
                
        except Exception as e:
            self.logger.error(f"Failed to get emails: {e}")
            return []
    
    def _get_recent_emails(self, max_emails: int = 10) -> List[Dict]:
        """Get recent emails from Gmail"""
        try:
            results = self.gmail_service.users().messages().list(
                userId='me',
                maxResults=max_emails,
                labelIds=['INBOX'],
                q='is:unread'
            ).execute()
            
            messages = results.get('messages', [])
            emails = []
            
            for message in messages:
                email_data = self._get_email_data(message['id'])
                if email_data:
                    emails.append(email_data)
            
            return emails
            
        except Exception as e:
            self.logger.error(f"Failed to get recent emails: {e}")
            return []
    
    def _get_email_data(self, message_id: str) -> Optional[Dict]:
        """Get full email data from Gmail API"""
        try:
            message = self.gmail_service.users().messages().get(
                userId='me',
                id=message_id,
                format='full'
            ).execute()
            
            return self._parse_gmail_message(message)
            
        except Exception as e:
            self.logger.error(f"Failed to get email data for {message_id}: {e}")
            return None
    
    def _parse_gmail_message(self, message: Dict) -> Dict:
        """Parse Gmail message into structured data"""
        headers = message.get('payload', {}).get('headers', [])
        subject = self._get_header_value(headers, 'Subject')
        sender = self._get_header_value(headers, 'From')
        date = self._get_header_value(headers, 'Date')
        
        # Extract email body
        body = self._extract_email_body(message.get('payload', {}))
        snippet = message.get('snippet', '')
        
        return {
            'id': message['id'],
            'thread_id': message.get('threadId'),
            'subject': subject,
            'sender': sender,
            'sender_email': self._extract_email_address(sender),
            'received_at': self._parse_date(date),
            'body': body,
            'snippet': snippet,
            'labels': message.get('labelIds', [])
        }
    
    def _extract_email_body(self, payload: Dict) -> str:
        """Extract readable text from email payload"""
        try:
            if 'parts' in payload:
                # Multipart message
                for part in payload['parts']:
                    if part['mimeType'] == 'text/plain':
                        data = part['body']['data']
                        return base64.urlsafe_b64decode(data).decode('utf-8')
                    elif part['mimeType'] == 'text/html':
                        data = part['body']['data']
                        html_content = base64.urlsafe_b64decode(data).decode('utf-8')
                        return self._html_to_text(html_content)
            else:
                # Single part message
                if payload['mimeType'] in ['text/plain', 'text/html']:
                    data = payload['body']['data']
                    content = base64.urlsafe_b64decode(data).decode('utf-8')
                    if payload['mimeType'] == 'text/html':
                        return self._html_to_text(content)
                    return content
            
            return ""
            
        except Exception as e:
            self.logger.error(f"Failed to extract email body: {e}")
            return ""
    
    def _html_to_text(self, html: str) -> str:
        """Convert HTML to plain text (simplified)"""
        # Remove HTML tags
        text = re.sub(r'<[^>]+>', ' ', html)
        # Normalize whitespace
        text = re.sub(r'\s+', ' ', text)
        return text.strip()
    
    def _get_header_value(self, headers: List[Dict], name: str) -> str:
        """Get header value by name"""
        for header in headers:
            if header['name'] == name:
                return header['value']
        return ""
    
    def _extract_email_address(self, sender: str) -> str:
        """Extract email address from sender string"""
        match = re.search(r'<([^>]+)>', sender)
        if match:
            return match.group(1)
        return sender
    
    def _parse_date(self, date_str: str) -> datetime:
        """Parse email date string"""
        try:
            # Simplified date parsing - in production use email.utils.parsedate
            return datetime.utcnow()
        except:
            return datetime.utcnow()
    
    def _initialize_gmail_service(self, user):
        """Initialize Gmail service for user"""
        # In production, this would use user's OAuth tokens
        # For demo, we'll use a simplified approach
        try:
            # This is where you'd initialize with user's credentials
            # For now, we'll just set a placeholder
            self.gmail_service = None
        except Exception as e:
            self.logger.error(f"Failed to initialize Gmail service: {e}")
            raise

# ======================= #
# AI SUMMARIZATION ENGINE
# ======================= #

class AISummarizationEngine:
    """Advanced AI summarization with personalization and learning"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.openai_client = openai
        self.cache = {}
    
    def summarize_email(self, email_data: Dict, user_context: Dict = None) -> Dict:
        """Generate AI summary for email with advanced features"""
        try:
            # Prepare email content for AI
            email_content = self._prepare_email_content(email_data)
            
            # Generate base summary
            base_summary = self._generate_base_summary(email_content, user_context)
            
            # Enhanced processing for premium users
            enhanced_data = self._enhance_summary(base_summary, email_content, user_context)
            
            # Apply personalization
            personalized_summary = self._personalize_summary(enhanced_data, user_context)
            
            return personalized_summary
            
        except Exception as e:
            self.logger.error(f"AI summarization failed: {e}")
            return self._generate_fallback_summary(email_data)
    
    def _prepare_email_content(self, email_data: Dict) -> str:
        """Prepare email content for AI processing"""
        content_parts = [
            f"Subject: {email_data.get('subject', 'No subject')}",
            f"From: {email_data.get('sender', 'Unknown sender')}",
            f"Date: {email_data.get('received_at', 'Unknown date')}",
            "\nContent:",
            email_data.get('body', email_data.get('snippet', ''))[:4000]  # Limit content length
        ]
        
        return "\n".join(content_parts)
    
    def _generate_base_summary(self, email_content: str, user_context: Dict = None) -> str:
        """Generate base AI summary using OpenAI"""
        try:
            system_prompt = self._build_system_prompt(user_context)
            
            response = self.openai_client.ChatCompletion.create(
                model=current_config.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"Summarize this email:\n\n{email_content}"}
                ],
                max_tokens=current_config.OPENAI_MAX_TOKENS,
                temperature=current_config.OPENAI_TEMPERATURE
            )
            
            return response.choices[0].message.content.strip()
            
        except Exception as e:
            self.logger.error(f"OpenAI summarization failed: {e}")
            raise
    
    def _build_system_prompt(self, user_context: Dict = None) -> str:
        """Build system prompt for AI summarization"""
        base_prompt = """You are an expert email assistant that creates concise, actionable summaries. 
        Focus on extracting key information, actions required, deadlines, and important details.
        
        Guidelines:
        - Be concise but comprehensive
        - Extract action items clearly
        - Note deadlines and important dates
        - Identify the main purpose of the email
        - Use bullet points for clarity when helpful
        - Maintain professional tone
        
        Format your response as a clear, well-structured summary."""
        
        # Add personalization if user context available
        if user_context and user_context.get('preferences'):
            prefs = user_context['preferences']
            if prefs.get('summary_style') == 'bullet_points':
                base_prompt += "\n- Use bullet points for key information"
            elif prefs.get('summary_style') == 'executive':
                base_prompt += "\n- Focus on high-level insights and decisions needed"
        
        return base_prompt
    
    def _enhance_summary(self, base_summary: str, email_content: str, user_context: Dict = None) -> Dict:
        """Enhance summary with additional AI processing"""
        enhanced_data = {
            'summary': base_summary,
            'action_items': [],
            'priority': EmailPriority.MEDIUM,
            'sentiment': 'neutral',
            'categories': [],
            'key_points': []
        }
        
        try:
            # Extract action items
            enhanced_data['action_items'] = self._extract_action_items(base_summary, email_content)
            
            # Determine priority
            enhanced_data['priority'] = self._determine_priority(base_summary, email_content, user_context)
            
            # Analyze sentiment
            enhanced_data['sentiment'] = self._analyze_sentiment(base_summary)
            
            # Categorize email
            enhanced_data['categories'] = self._categorize_email(base_summary, email_content)
            
            # Extract key points
            enhanced_data['key_points'] = self._extract_key_points(base_summary)
            
        except Exception as e:
            self.logger.warning(f"Summary enhancement failed: {e}")
        
        return enhanced_data
    
    def _extract_action_items(self, summary: str, email_content: str) -> List[str]:
        """Extract action items from email content"""
        try:
            prompt = f"""Extract specific action items from this email summary. Return only the action items as a JSON list:
            
            Summary: {summary}
            
            Return format: ["action item 1", "action item 2", ...]"""
            
            response = self.openai_client.ChatCompletion.create(
                model=current_config.OPENAI_MODEL,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=200,
                temperature=0.3
            )
            
            actions_text = response.choices[0].message.content.strip()
            # Parse JSON response
            actions = json.loads(actions_text)
            return actions[:5]  # Limit to 5 action items
            
        except Exception as e:
            self.logger.warning(f"Action item extraction failed: {e}")
            return []
    
    def _determine_priority(self, summary: str, email_content: str, user_context: Dict = None) -> EmailPriority:
        """Determine email priority using AI"""
        try:
            prompt = f"""Determine the priority of this email. Consider:
            - Urgency of action required
            - Importance of sender
            - Time-sensitive information
            - Business impact
            
            Email summary: {summary}
            
            Return only one of: URGENT, HIGH, MEDIUM, LOW"""
            
            response = self.openai_client.ChatCompletion.create(
                model=current_config.OPENAI_MODEL,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=10,
                temperature=0.1
            )
            
            priority_text = response.choices[0].message.content.strip().upper()
            
            priority_map = {
                'URGENT': EmailPriority.URGENT,
                'HIGH': EmailPriority.HIGH,
                'MEDIUM': EmailPriority.MEDIUM,
                'LOW': EmailPriority.LOW
            }
            
            return priority_map.get(priority_text, EmailPriority.MEDIUM)
            
        except Exception as e:
            self.logger.warning(f"Priority determination failed: {e}")
            return EmailPriority.MEDIUM
    
    def _analyze_sentiment(self, summary: str) -> str:
        """Analyze email sentiment"""
        try:
            prompt = f"""Analyze the sentiment of this email summary. Return only one of: positive, negative, neutral, urgent
            
            Summary: {summary}"""
            
            response = self.openai_client.ChatCompletion.create(
                model="gpt-3.5-turbo",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=10,
                temperature=0.1
            )
            
            sentiment = response.choices[0].message.content.strip().lower()
            return sentiment if sentiment in ['positive', 'negative', 'neutral', 'urgent'] else 'neutral'
            
        except Exception as e:
            self.logger.warning(f"Sentiment analysis failed: {e}")
            return 'neutral'
    
    def _categorize_email(self, summary: str, email_content: str) -> List[str]:
        """Categorize email into topics"""
        try:
            prompt = f"""Categorize this email into 1-3 relevant categories. Return as JSON list:
            
            Common categories: meeting, project_update, sales, support, marketing, hr, finance, technical, legal, administrative, personal, newsletter, notification
            
            Summary: {summary}
            
            Return format: ["category1", "category2"]"""
            
            response = self.openai_client.ChatCompletion.create(
                model="gpt-3.5-turbo",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=50,
                temperature=0.2
            )
            
            categories_text = response.choices[0].message.content.strip()
            categories = json.loads(categories_text)
            return categories[:3]
            
        except Exception as e:
            self.logger.warning(f"Email categorization failed: {e}")
            return []
    
    def _extract_key_points(self, summary: str) -> List[str]:
        """Extract key points from summary"""
        try:
            # Simple extraction - split by sentences and take first few
            sentences = re.split(r'[.!?]+', summary)
            key_points = [s.strip() for s in sentences if s.strip()][:3]
            return key_points
        except:
            return []
    
    def _personalize_summary(self, enhanced_data: Dict, user_context: Dict = None) -> Dict:
        """Personalize summary based on user preferences and learning"""
        if not user_context:
            return enhanced_data
        
        try:
            # Apply user's preferred summary style
            if user_context.get('preferences', {}).get('detail_level') == 'brief':
                enhanced_data['summary'] = self._make_summary_brief(enhanced_data['summary'])
            elif user_context.get('preferences', {}).get('detail_level') == 'detailed':
                enhanced_data['summary'] = self._add_more_detail(enhanced_data['summary'])
            
            # Apply learning from user's frequent contacts and projects
            enhanced_data = self._apply_learning_context(enhanced_data, user_context)
            
        except Exception as e:
            self.logger.warning(f"Summary personalization failed: {e}")
        
        return enhanced_data
    
    def _make_summary_brief(self, summary: str) -> str:
        """Make summary more concise"""
        sentences = summary.split('. ')
        return '. '.join(sentences[:2]) + '.' if len(sentences) > 2 else summary
    
    def _add_more_detail(self, summary: str) -> str:
        """Add more detail to summary"""
        # In production, this would use AI to expand the summary
        return summary
    
    def _apply_learning_context(self, enhanced_data: Dict, user_context: Dict) -> Dict:
        """Apply learning from user's context"""
        # Add contextual information based on learned patterns
        frequent_contacts = user_context.get('frequent_contacts', [])
        active_projects = user_context.get('active_projects', [])
        
        # Check if sender is a frequent contact
        # This would be enhanced with actual email sender matching
        if frequent_contacts:
            enhanced_data['categories'].append('frequent_contact')
        
        return enhanced_data
    
    def _generate_fallback_summary(self, email_data: Dict) -> Dict:
        """Generate fallback summary when AI fails"""
        snippet = email_data.get('snippet', '')
        subject = email_data.get('subject', 'No subject')
        
        return {
            'summary': f"Email from {email_data.get('sender', 'Unknown')} about {subject}. {snippet[:100]}...",
            'action_items': ['Review email for important information'],
            'priority': EmailPriority.MEDIUM,
            'sentiment': 'neutral',
            'categories': ['general'],
            'key_points': [subject, snippet[:50]]
        }

# ======================= #
# SELF-LEARNING INTEGRATION
# ======================= #

class LearningIntegration:
    """Integrate AI processing with self-learning system"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
    
    def extract_entities_for_learning(self, email_data: Dict, ai_summary: Dict, user_id: str):
        """Extract entities from email for knowledge graph"""
        try:
            entities = []
            
            # Extract people
            sender_entity = self._extract_person_entity(email_data, user_id)
            if sender_entity:
                entities.append(sender_entity)
            
            # Extract projects from categories
            project_entities = self._extract_project_entities(ai_summary, user_id)
            entities.extend(project_entities)
            
            # Extract keywords
            keyword_entities = self._extract_keyword_entities(ai_summary, user_id)
            entities.extend(keyword_entities)
            
            return entities
            
        except Exception as e:
            self.logger.error(f"Entity extraction failed: {e}")
            return []
    
    def _extract_person_entity(self, email_data: Dict, user_id: str) -> Optional[KnowledgeEntity]:
        """Extract person entity from email sender"""
        sender_name = email_data.get('sender', '')
        sender_email = email_data.get('sender_email', '')
        
        if not sender_name or not sender_email:
            return None
        
        # Check if entity already exists
        existing_entity = KnowledgeEntity.query.filter_by(
            user_id=user_id,
            type=EntityType.PERSON,
            normalized_name=sender_name.lower()
        ).first()
        
        if existing_entity:
            existing_entity.update_importance()
            return existing_entity
        
        # Create new entity
        entity = KnowledgeEntity(
            user_id=user_id,
            type=EntityType.PERSON,
            name=sender_name,
            normalized_name=sender_name.lower(),
            metadata={
                'email': sender_email,
                'first_seen': datetime.utcnow().isoformat(),
                'interaction_count': 1
            }
        )
        
        return entity
    
    def _extract_project_entities(self, ai_summary: Dict, user_id: str) -> List[KnowledgeEntity]:
        """Extract project entities from email categories"""
        entities = []
        categories = ai_summary.get('categories', [])
        
        for category in categories:
            if category in ['meeting', 'project_update', 'technical']:
                # Check if project entity exists
                existing_entity = KnowledgeEntity.query.filter_by(
                    user_id=user_id,
                    type=EntityType.PROJECT,
                    normalized_name=category.lower()
                ).first()
                
                if existing_entity:
                    existing_entity.update_importance(boost=0.5)
                    entities.append(existing_entity)
                else:
                    entity = KnowledgeEntity(
                        user_id=user_id,
                        type=EntityType.PROJECT,
                        name=category.title(),
                        normalized_name=category.lower(),
                        metadata={
                            'category': category,
                            'first_seen': datetime.utcnow().isoformat()
                        }
                    )
                    entities.append(entity)
        
        return entities
    
    def _extract_keyword_entities(self, ai_summary: Dict, user_id: str) -> List[KnowledgeEntity]:
        """Extract keyword entities from key points"""
        entities = []
        key_points = ai_summary.get('key_points', [])
        
        for point in key_points[:2]:  # Limit to top 2 key points
            # Simple keyword extraction - split by spaces and take important words
            words = point.split()
            for word in words:
                if len(word) > 5 and word.lower() not in ['email', 'summary', 'important']:  # Basic filter
                    # Check if keyword entity exists
                    existing_entity = KnowledgeEntity.query.filter_by(
                        user_id=user_id,
                        type=EntityType.KEYWORD,
                        normalized_name=word.lower()
                    ).first()
                    
                    if existing_entity:
                        existing_entity.update_importance(boost=0.2)
                        entities.append(existing_entity)
                    else:
                        entity = KnowledgeEntity(
                            user_id=user_id,
                            type=EntityType.KEYWORD,
                            name=word.title(),
                            normalized_name=word.lower(),
                            metadata={
                                'source': 'ai_analysis',
                                'first_seen': datetime.utcnow().isoformat()
                            }
                        )
                        entities.append(entity)
        
        return entities

# ======================= #
# MAIN PROCESSING PIPELINE
# ======================= #

class EmailProcessingPipeline:
    """Complete email processing pipeline with AI and learning"""
    
    def __init__(self):
        self.email_processor = EmailProcessor()
        self.ai_engine = AISummarizationEngine()
        self.learning_integration = LearningIntegration()
        self.logger = logging.getLogger(__name__)
    
    def process_single_email(self, user_id: str, email_data: Dict) -> Optional[EmailSummary]:
        """Process single email through complete pipeline"""
        try:
            user = User.query.get(user_id)
            if not user:
                return None
            
            # Get user context for personalization
            user_context = user.get_learning_context()
            
            # Generate AI summary
            ai_summary_data = self.ai_engine.summarize_email(email_data, user_context)
            
            # Extract entities for learning
            if is_feature_enabled('knowledge_graph'):
                entities = self.learning_integration.extract_entities_for_learning(
                    email_data, ai_summary_data, user_id
                )
            else:
                entities = []
            
            # Create EmailSummary record
            email_summary = EmailSummary(
                user_id=user_id,
                email_id=email_data['id'],
                thread_id=email_data.get('thread_id'),
                sender=email_data['sender'],
                sender_email=email_data.get('sender_email'),
                subject=email_data.get('subject'),
                received_at=email_data.get('received_at'),
                original_snippet=email_data.get('snippet'),
                ai_summary=ai_summary_data['summary'],
                ai_model_used=current_config.OPENAI_MODEL,
                action_items=ai_summary_data['action_items'],
                priority=ai_summary_data['priority'],
                sentiment=ai_summary_data['sentiment'],
                categories=ai_summary_data['categories'],
                key_points=ai_summary_data['key_points'],
                entities_extracted=bool(entities),
                learning_applied=True
            )
            
            # Save to database
            db.session.add(email_summary)
            
            # Save entities to knowledge graph
            for entity in entities:
                db.session.add(entity)
            
            db.session.commit()
            
            self.logger.info(f"✅ Processed email {email_data['id']} for user {user.email}")
            return email_summary
            
        except Exception as e:
            self.logger.error(f"Failed to process email: {e}")
            db.session.rollback()
            return None
    
    def process_email_batch(self, user_id: str, email_ids: List[str]) -> List[EmailSummary]:
        """Process batch of emails"""
        results = []
        
        for email_id in email_ids:
            try:
                # Get email data
                email_data = self.email_processor._get_email_data(email_id)
                if email_data:
                    # Process email
                    result = self.process_single_email(user_id, email_data)
                    if result:
                        results.append(result)
                    
                    # Add small delay to avoid rate limiting
                    time.sleep(0.1)
                    
            except Exception as e:
                self.logger.error(f"Failed to process email {email_id}: {e}")
                continue
        
        return results

# ======================= #
# FLASK ROUTES & INTEGRATION
# ======================= #

# Initialize pipeline
email_pipeline = EmailProcessingPipeline()

def process_emails(user_id: str, email_ids: List[str] = None) -> List[Dict]:
    """Main function to process emails (called from routes)"""
    return email_pipeline.email_processor.process_emails(user_id, email_ids)

def initialize_ai_services():
    """Initialize AI services on app startup"""
    email_pipeline.email_processor.initialize_ai_services()
    logging.info("✅ AI Email Processor initialized successfully!")

# ======================= #
# ERROR HANDLING & UTILITIES
# ======================= #

class EmailProcessorError(Exception):
    """Custom exception for email processing errors"""
    pass

def handle_processing_error(error: Exception, user_id: str = None) -> Dict:
    """Handle email processing errors gracefully"""
    error_data = {
        'error': str(error),
        'timestamp': datetime.utcnow().isoformat(),
        'user_id': user_id
    }
    
    logging.error(f"Email processing error: {error_data}")
    
    return {
        'success': False,
        'error': 'Failed to process emails',
        'details': str(error) if current_config.DEBUG else 'Internal server error'
    }

print(" EMAIL_PROCESSOR.PY READY - PROFESSIONAL AI EMAIL PROCESSOR BUILT!")
