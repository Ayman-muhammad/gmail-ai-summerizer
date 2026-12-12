"""
AI Utilities for Gmail AI Summarizer

Advanced AI integration with OpenAI, embedding generation, and prompt management.
Core intelligence layer for the self-learning email summarization system.
"""

from openai import OpenAI

import os
from dotenv import load_dotenv
from pathlib import Path

# Load .env from the project root (even if running inside /auth)
env_path = Path(__file__).resolve().parent.parent / '.env'
load_dotenv(dotenv_path=env_path)
import openai
import json
import logging
from typing import Dict, List, Any, Optional, Tuple
import time
import asyncio
from datetime import datetime
import tiktoken
import backoff
import numpy as np
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
import hashlib
import redis

logger = logging.getLogger(__name__)

class AIClient:
    """
    Advanced AI client with retry logic, token management, and cost optimization
    """
    
    def __init__(self):
        self.api_key = os.getenv("OPENAI_API_KEY")
        if not self.api_key:
            raise ValueError(" Missing OPENAI_API_KEY environment variable.")
        self.client = OpenAI(api_key=self.api_key)
        self.organization = os.getenv('OPENAI_ORG_ID')
        self.redis_client = redis.from_url(os.getenv('REDIS_URL', 'redis://localhost:6379'))
        
        # Initialize OpenAI client
        self.client = openai.OpenAI(
            api_key=self.api_key,
            organization=self.organization
        )
        
        # Model configurations
        self.models = {
            'summarization': os.getenv('AI_MODEL_SUMMARY', 'gpt-4-1106-preview'),
            'entity_extraction': os.getenv('AI_MODEL_ENTITY', 'gpt-3.5-turbo-1106'),
            'classification': os.getenv('AI_MODEL_CLASSIFY', 'gpt-3.5-turbo-1106'),
            'embedding': os.getenv('AI_MODEL_EMBEDDING', 'text-embedding-3-small')
        }
        
        # Token encoders for different models
        self.encoders = {
            'gpt-4': tiktoken.encoding_for_model('gpt-4'),
            'gpt-3.5-turbo': tiktoken.encoding_for_model('gpt-3.5-turbo'),
            'default': tiktoken.get_encoding('cl100k_base')
        }
        
        # Cost tracking (per 1K tokens)
        self.cost_rates = {
            'gpt-4-1106-preview': {'input': 0.01, 'output': 0.03},
            'gpt-4': {'input': 0.03, 'output': 0.06},
            'gpt-3.5-turbo-1106': {'input': 0.001, 'output': 0.002},
            'gpt-3.5-turbo': {'input': 0.0015, 'output': 0.002},
            'text-embedding-3-small': {'input': 0.00002, 'output': 0.0}
        }
        
        self.total_cost = 0.0
        self.total_tokens = 0
        
        logger.info(f"AI Client initialized with model: {self.models['summarization']}")
    
    def get_encoder(self, model: str) -> tiktoken.Encoding:
        """Get appropriate tokenizer for model"""
        if model in self.encoders:
            return self.encoders[model]
        return self.encoders['default']
    
    def count_tokens(self, text: str, model: str = 'gpt-4') -> int:
        """Count tokens in text for a specific model"""
        try:
            encoder = self.get_encoder(model)
            return len(encoder.encode(text))
        except Exception as e:
            logger.warning(f"Token counting failed: {str(e)}")
            # Fallback: rough estimate
            return len(text.split()) * 1.3
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=4, max=10),
        retry=retry_if_exception_type((openai.APIConnectionError, openai.APITimeoutError, openai.RateLimitError))
    )
    async def summarize_email(self, email_data: Dict[str, Any], user_context: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Generate intelligent email summary with context awareness
        
        Args:
            email_data: Processed email data
            user_context: User preferences and knowledge context
            
        Returns:
            Structured summary with metadata
        """
        try:
            # Generate cache key
            cache_key = self._generate_cache_key('summary', email_data, user_context)
            
            # Check cache
            cached_result = self._get_cached_result(cache_key)
            if cached_result:
                logger.debug("Returning cached summary")
                return cached_result
            
            # Prepare prompt with context
            prompt = self._build_summary_prompt(email_data, user_context)
            
            # Estimate tokens and optimize
            token_count = self.count_tokens(prompt, self.models['summarization'])
            max_tokens = self._calculate_max_tokens(token_count)
            
            # API call with retry logic
            response = await asyncio.get_event_loop().run_in_executor(
                None, 
                lambda: self.client.chat.completions.create(
                    model=self.models['summarization'],
                    messages=[
                        {"role": "system", "content": self._get_system_prompt('summarization', user_context)},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=max_tokens,
                    temperature=0.3,  # Lower temperature for consistent summaries
                    top_p=0.9,
                    presence_penalty=0.1,
                    frequency_penalty=0.1
                )
            )
            
            # Parse response
            summary_text = response.choices[0].message.content.strip()
            structured_summary = self._parse_summary_response(summary_text, email_data)
            
            # Add metadata
            structured_summary.update({
                'model_used': self.models['summarization'],
                'token_usage': {
                    'prompt_tokens': response.usage.prompt_tokens,
                    'completion_tokens': response.usage.completion_tokens,
                    'total_tokens': response.usage.total_tokens
                },
                'cost': self._calculate_cost(response.usage, self.models['summarization']),
                'cached': False
            })
            
            # Update tracking
            self._update_usage_metrics(response.usage, self.models['summarization'])
            
            # Cache result
            self._cache_result(cache_key, structured_summary, ttl=3600)  # 1 hour cache
            
            logger.info(f"Generated summary for email: {email_data.get('subject', 'Unknown')}")
            return structured_summary
            
        except openai.APIError as e:
            logger.error(f"OpenAI API error: {str(e)}")
            raise AIException(f"AI service error: {str(e)}")
        except Exception as e:
            logger.error(f"Summary generation failed: {str(e)}")
            raise AIException(f"Failed to generate summary: {str(e)}")
    
    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=1, min=2, max=5)
    )
    async def extract_entities(self, email_data: Dict[str, Any]) -> Dict[str, List[str]]:
        """
        Extract entities from email content for knowledge graph
        
        Args:
            email_data: Processed email data
            
        Returns:
            Dictionary of entity types and values
        """
        try:
            cache_key = self._generate_cache_key('entities', email_data)
            cached_result = self._get_cached_result(cache_key)
            if cached_result:
                return cached_result
            
            prompt = self._build_entity_extraction_prompt(email_data)
            
            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.client.chat.completions.create(
                    model=self.models['entity_extraction'],
                    messages=[
                        {"role": "system", "content": self._get_system_prompt('entity_extraction')},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=500,
                    temperature=0.1,  # Very low temperature for consistent extraction
                    response_format={"type": "json_object"}
                )
            )
            
            entity_text = response.choices[0].message.content.strip()
            entities = self._parse_entity_response(entity_text)
            
            # Add metadata
            entities['metadata'] = {
                'model_used': self.models['entity_extraction'],
                'token_usage': {
                    'prompt_tokens': response.usage.prompt_tokens,
                    'completion_tokens': response.usage.completion_tokens,
                    'total_tokens': response.usage.total_tokens
                },
                'cost': self._calculate_cost(response.usage, self.models['entity_extraction']),
                'cached': False
            }
            
            self._update_usage_metrics(response.usage, self.models['entity_extraction'])
            self._cache_result(cache_key, entities, ttl=7200)  # 2 hour cache
            
            return entities
            
        except Exception as e:
            logger.error(f"Entity extraction failed: {str(e)}")
            raise AIException(f"Failed to extract entities: {str(e)}")
    
    @retry(
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=1, min=2, max=5)
    )
    async def classify_email(self, email_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Classify email content for routing and prioritization
        
        Args:
            email_data: Processed email data
            
        Returns:
            Classification results with confidence
        """
        try:
            cache_key = self._generate_cache_key('classification', email_data)
            cached_result = self._get_cached_result(cache_key)
            if cached_result:
                return cached_result
            
            prompt = self._build_classification_prompt(email_data)
            
            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.client.chat.completions.create(
                    model=self.models['classification'],
                    messages=[
                        {"role": "system", "content": self._get_system_prompt('classification')},
                        {"role": "user", "content": prompt}
                    ],
                    max_tokens=200,
                    temperature=0.1,
                    response_format={"type": "json_object"}
                )
            )
            
            classification_text = response.choices[0].message.content.strip()
            classification = self._parse_classification_response(classification_text)
            
            # Add metadata
            classification['metadata'] = {
                'model_used': self.models['classification'],
                'token_usage': response.usage.total_tokens,
                'cost': self._calculate_cost(response.usage, self.models['classification']),
                'cached': False
            }
            
            self._update_usage_metrics(response.usage, self.models['classification'])
            self._cache_result(cache_key, classification, ttl=1800)  # 30 minute cache
            
            return classification
            
        except Exception as e:
            logger.error(f"Email classification failed: {str(e)}")
            raise AIException(f"Failed to classify email: {str(e)}")
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10)
    )
    async def generate_embeddings(self, text: str, model: str = None) -> List[float]:
        """
        Generate embeddings for text similarity and clustering
        
        Args:
            text: Input text to embed
            model: Embedding model to use
            
        Returns:
            Vector embedding
        """
        try:
            if not text.strip():
                return [0.0] * 1536  # Default empty embedding
            
            model = model or self.models['embedding']
            cache_key = self._generate_cache_key('embedding', text)
            cached_result = self._get_cached_result(cache_key)
            
            if cached_result:
                return cached_result
            
            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.client.embeddings.create(
                    input=text,
                    model=model
                )
            )
            
            embedding = response.data[0].embedding
            
            # Update metrics
            self._update_usage_metrics(
                {'prompt_tokens': response.usage.prompt_tokens, 'completion_tokens': 0},
                model
            )
            
            # Cache embedding (long TTL since they don't change)
            self._cache_result(cache_key, embedding, ttl=86400)  # 24 hours
            
            return embedding
            
        except Exception as e:
            logger.error(f"Embedding generation failed: {str(e)}")
            raise AIException(f"Failed to generate embedding: {str(e)}")
    
    def _build_summary_prompt(self, email_data: Dict[str, Any], user_context: Optional[Dict] = None) -> str:
        """Build sophisticated summary prompt with context"""
        subject = email_data.get('subject', 'No Subject')
        body = email_data.get('body_text', '') or email_data.get('body_html', '')
        sender = email_data.get('from', {}).get('name', 'Unknown Sender')
        
        # Build context-aware prompt
        prompt_parts = [
            f"EMAIL SUBJECT: {subject}",
            f"FROM: {sender}",
            f"DATE: {email_data.get('date', 'Unknown')}",
            "\nEMAIL CONTENT:",
            body[:8000]  # Limit content length
        ]
        
        # Add user context if available
        if user_context:
            context_parts = []
            if user_context.get('preferred_topics'):
                context_parts.append(f"User is particularly interested in: {', '.join(user_context['preferred_topics'])}")
            if user_context.get('avoided_topics'):
                context_parts.append(f"User wants to minimize focus on: {', '.join(user_context['avoided_topics'])}")
            if user_context.get('summary_style'):
                context_parts.append(f"Preferred summary style: {user_context['summary_style']}")
            
            if context_parts:
                prompt_parts.append("\nUSER CONTEXT:")
                prompt_parts.extend(context_parts)
        
        prompt_parts.extend([
            "\nINSTRUCTIONS:",
            "1. Create a concise but comprehensive summary",
            "2. Extract 3-5 key bullet points",
            "3. Assess urgency/priority (low, medium, high, critical)",
            "4. Identify required actions if any",
            "5. Categorize the email content",
            "6. Note any deadlines or time-sensitive information",
            "\nRespond in JSON format with: summary, key_points, priority, category, actions, deadlines"
        ])
        
        return "\n".join(prompt_parts)
    
    def _build_entity_extraction_prompt(self, email_data: Dict[str, Any]) -> str:
        """Build entity extraction prompt"""
        subject = email_data.get('subject', '')
        body = email_data.get('body_text', '') or email_data.get('body_html', '')
        
        return f"""
        Extract entities from this email for knowledge graph population:
        
        SUBJECT: {subject}
        CONTENT: {body[:4000]}
        
        Extract and categorize the following entity types:
        - people: Names of people mentioned
        - organizations: Companies, teams, groups
        - projects: Project names, initiatives
        - topics: Key discussion topics, subjects
        - dates: Specific dates, deadlines, timeframes
        - locations: Physical locations, places
        - products: Products, services, tools mentioned
        
        Return as JSON with arrays for each entity type.
        Only include entities that are clearly referenced in the text.
        """
    
    def _build_classification_prompt(self, email_data: Dict[str, Any]) -> str:
        """Build email classification prompt"""
        subject = email_data.get('subject', '')
        body = email_data.get('body_text', '') or email_data.get('body_html', '')
        sender = email_data.get('from', {}).get('email', '')
        
        return f"""
        Classify this email for routing and prioritization:
        
        FROM: {sender}
        SUBJECT: {subject}
        CONTENT: {body[:2000]}
        
        Provide classification in JSON format with:
        - primary_category: work, personal, newsletter, notification, social, marketing, other
        - urgency: low, medium, high, critical
        - requires_action: boolean
        - response_needed: boolean
        - reading_time_estimate: quick (<2min), medium (2-5min), long (>5min)
        - confidence: 0.0 to 1.0
        
        Base urgency on content, not just headers. Consider tone and explicit requests.
        """
    
    def _get_system_prompt(self, task: str, user_context: Optional[Dict] = None) -> str:
        """Get system prompt for different tasks"""
        system_prompts = {
            'summarization': """You are an expert email assistant that creates concise, 
            actionable summaries. Focus on extracting the most important information 
            while maintaining context and accuracy. Adapt to the user's preferences 
            when provided.""",
            
            'entity_extraction': """You are a precise entity extraction system. 
            Identify and categorize entities mentioned in email content accurately. 
            Be conservative - only extract entities that are clearly referenced.""",
            
            'classification': """You are an email classification expert. 
            Analyze email content, tone, and context to provide accurate categorization 
            and prioritization. Be objective and consistent in your assessments."""
        }
        
        return system_prompts.get(task, "You are a helpful AI assistant.")
    
    def _parse_summary_response(self, response_text: str, email_data: Dict[str, Any]) -> Dict[str, Any]:
        """Parse and validate summary response"""
        try:
            # Try to parse as JSON first
            if response_text.strip().startswith('{'):
                summary_data = json.loads(response_text)
            else:
                # Fallback parsing for non-JSON responses
                summary_data = self._parse_text_summary(response_text)
            
            # Validate required fields
            required_fields = ['summary', 'key_points', 'priority', 'category']
            for field in required_fields:
                if field not in summary_data:
                    summary_data[field] = self._generate_fallback_value(field, email_data)
            
            # Ensure key_points is a list
            if isinstance(summary_data['key_points'], str):
                summary_data['key_points'] = [point.strip() for point in summary_data['key_points'].split('\n') if point.strip()]
            
            return summary_data
            
        except json.JSONDecodeError:
            logger.warning("Failed to parse JSON summary, using fallback")
            return self._generate_fallback_summary(email_data)
    
    def _parse_entity_response(self, response_text: str) -> Dict[str, List[str]]:
        """Parse entity extraction response"""
        try:
            entities = json.loads(response_text)
            
            # Ensure all entity types exist as lists
            expected_types = ['people', 'organizations', 'projects', 'topics', 'dates', 'locations', 'products']
            for entity_type in expected_types:
                if entity_type not in entities:
                    entities[entity_type] = []
                elif not isinstance(entities[entity_type], list):
                    entities[entity_type] = [entities[entity_type]]
            
            return entities
            
        except json.JSONDecodeError:
            logger.warning("Failed to parse entity JSON")
            return {entity_type: [] for entity_type in ['people', 'organizations', 'projects', 'topics', 'dates', 'locations', 'products']}
    
    def _parse_classification_response(self, response_text: str) -> Dict[str, Any]:
        """Parse classification response"""
        try:
            classification = json.loads(response_text)
            
            # Validate and normalize values
            if 'urgency' in classification:
                classification['urgency'] = classification['urgency'].lower()
            
            if 'primary_category' in classification:
                classification['primary_category'] = classification['primary_category'].lower()
            
            # Ensure confidence is a float
            if 'confidence' in classification:
                try:
                    classification['confidence'] = float(classification['confidence'])
                except (ValueError, TypeError):
                    classification['confidence'] = 0.5
            
            return classification
            
        except json.JSONDecodeError:
            logger.warning("Failed to parse classification JSON")
            return {
                'primary_category': 'other',
                'urgency': 'medium',
                'requires_action': False,
                'response_needed': False,
                'reading_time_estimate': 'medium',
                'confidence': 0.5
            }
    
    def _generate_cache_key(self, task: str, *args) -> str:
        """Generate cache key for AI results"""
        content = f"{task}_{json.dumps(args, sort_keys=True)}"
        return f"ai_cache:{hashlib.md5(content.encode()).hexdigest()}"
    
    def _get_cached_result(self, cache_key: str) -> Any:
        """Get cached AI result"""
        try:
            cached = self.redis_client.get(cache_key)
            if cached:
                result = json.loads(cached)
                result['cached'] = True  # Mark as cached
                return result
        except Exception as e:
            logger.warning(f"Cache read failed: {str(e)}")
        return None
    
    def _cache_result(self, cache_key: str, result: Any, ttl: int = 3600) -> None:
        """Cache AI result"""
        try:
            # Don't cache results with errors
            if isinstance(result, dict) and result.get('error'):
                return
            
            self.redis_client.setex(
                cache_key,
                ttl,
                json.dumps(result)
            )
        except Exception as e:
            logger.warning(f"Cache write failed: {str(e)}")
    
    def _calculate_max_tokens(self, prompt_tokens: int) -> int:
        """Calculate appropriate max_tokens based on prompt length"""
        model_limits = {
            'gpt-4': 8192,
            'gpt-4-1106-preview': 128000,
            'gpt-3.5-turbo': 4096,
            'gpt-3.5-turbo-1106': 16384
        }
        
        model = self.models['summarization']
        max_context = model_limits.get(model, 4096)
        
        # Reserve tokens for response (20% of remaining or 1000, whichever smaller)
        remaining = max_context - prompt_tokens - 100  # Buffer
        return min(int(remaining * 0.2), 1000)
    
    def _calculate_cost(self, usage: Dict[str, int], model: str) -> float:
        """Calculate cost for API call"""
        if model not in self.cost_rates:
            return 0.0
        
        rates = self.cost_rates[model]
        input_cost = (usage.get('prompt_tokens', 0) / 1000) * rates['input']
        output_cost = (usage.get('completion_tokens', 0) / 1000) * rates['output']
        
        return input_cost + output_cost
    
    def _update_usage_metrics(self, usage: Dict[str, int], model: str) -> None:
        """Update usage tracking metrics"""
        self.total_tokens += usage.get('total_tokens', 0)
        cost = self._calculate_cost(usage, model)
        self.total_cost += cost
        
        # Update daily tracking in Redis
        today = datetime.now().strftime('%Y-%m-%d')
        daily_key = f"ai_usage:{today}"
        
        try:
            self.redis_client.hincrby(daily_key, 'total_tokens', usage.get('total_tokens', 0))
            self.redis_client.hincrbyfloat(daily_key, 'total_cost', cost)
            self.redis_client.expire(daily_key, 86400 * 7)  # Keep for 7 days
        except Exception as e:
            logger.warning(f"Usage tracking failed: {str(e)}")
    
    def _generate_fallback_summary(self, email_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generate fallback summary when AI fails"""
        subject = email_data.get('subject', 'No Subject')
        snippet = email_data.get('snippet', '')
        
        return {
            'summary': f"Email about {subject}. {snippet}",
            'key_points': [f"Subject: {subject}", f"Content: {snippet[:100]}..."],
            'priority': 'medium',
            'category': 'general',
            'actions': [],
            'deadlines': []
        }
    
    def _parse_text_summary(self, text: str) -> Dict[str, Any]:
        """Parse text-based summary response (fallback)"""
        # Simple parsing logic for non-JSON responses
        lines = [line.strip() for line in text.split('\n') if line.strip()]
        
        summary_data = {
            'summary': lines[0] if lines else 'No summary generated',
            'key_points': lines[1:4] if len(lines) > 1 else ['No key points extracted'],
            'priority': 'medium',
            'category': 'general'
        }
        
        return summary_data
    
    def _generate_fallback_value(self, field: str, email_data: Dict[str, Any]) -> Any:
        """Generate fallback values for missing fields"""
        fallbacks = {
            'summary': f"Email about {email_data.get('subject', 'unknown subject')}",
            'key_points': ['Review email content for details'],
            'priority': 'medium',
            'category': 'general'
        }
        return fallbacks.get(field, '')
    
    def get_usage_stats(self) -> Dict[str, Any]:
        """Get current usage statistics"""
        return {
            'total_tokens': self.total_tokens,
            'total_cost': round(self.total_cost, 4),
            'models_used': list(set(self.models.values()))
        }
    
    def clear_cache(self, pattern: str = "ai_cache:*") -> int:
        """Clear AI cache entries"""
        try:
            keys = self.redis_client.keys(pattern)
            if keys:
                return self.redis_client.delete(*keys)
            return 0
        except Exception as e:
            logger.error(f"Cache clearance failed: {str(e)}")
            return 0


class EmbeddingGenerator:
    """
    Advanced embedding generation and management for semantic search
    """
    
    def __init__(self, ai_client: AIClient):
        self.ai_client = ai_client
        self.dimension = 1536  # text-embedding-3-small dimension
    
    async def generate_document_embedding(self, text: str) -> List[float]:
        """Generate embedding for document text"""
        return await self.ai_client.generate_embeddings(text)
    
    async def batch_generate_embeddings(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for multiple texts (with rate limiting)"""
        embeddings = []
        
        for i, text in enumerate(texts):
            if text.strip():
                embedding = await self.generate_document_embedding(text)
                embeddings.append(embedding)
            else:
                embeddings.append([0.0] * self.dimension)
            
            # Rate limiting
            if (i + 1) % 10 == 0:
                await asyncio.sleep(0.1)
        
        return embeddings
    
    def calculate_similarity(self, embedding1: List[float], embedding2: List[float]) -> float:
        """Calculate cosine similarity between embeddings"""
        try:
            vec1 = np.array(embedding1)
            vec2 = np.array(embedding2)
            
            # Handle zero vectors
            if np.all(vec1 == 0) or np.all(vec2 == 0):
                return 0.0
            
            similarity = np.dot(vec1, vec2) / (np.linalg.norm(vec1) * np.linalg.norm(vec2))
            return float(similarity)
        except Exception as e:
            logger.warning(f"Similarity calculation failed: {str(e)}")
            return 0.0


class PromptManager:
    """
    Dynamic prompt management for personalized AI interactions
    """
    
    def __init__(self):
        self.prompt_templates = self._load_prompt_templates()
    
    def _load_prompt_templates(self) -> Dict[str, str]:
        """Load prompt templates for different tasks"""
        return {
            'summary_basic': """Summarize this email concisely: {content}""",
            
            'summary_detailed': """Create a comprehensive summary of this email with key points: {content}""",
            
            'summary_actionable': """Summarize this email focusing on actions required and deadlines: {content}""",
            
            'entity_extraction_standard': """Extract entities from: {content}""",
            
            'classification_standard': """Classify this email: {content}"""
        }
    
    def get_prompt(self, template_name: str, context: Dict[str, Any]) -> str:
        """Get formatted prompt with context"""
        template = self.prompt_templates.get(template_name, '{content}')
        
        # Simple template formatting
        prompt = template.format(**context)
        
        # Add dynamic adjustments based on context
        if context.get('user_preferences'):
            prompt = self._personalize_prompt(prompt, context['user_preferences'])
        
        return prompt
    
    def _personalize_prompt(self, prompt: str, preferences: Dict[str, Any]) -> str:
        """Personalize prompt based on user preferences"""
        # Add personalization instructions based on learned preferences
        personalization_parts = []
        
        if preferences.get('preferred_topics'):
            personalization_parts.append(f"Focus on topics: {', '.join(preferences['preferred_topics'])}")
        
        if preferences.get('avoided_topics'):
            personalization_parts.append(f"Minimize focus on: {', '.join(preferences['avoided_topics'])}")
        
        if preferences.get('summary_style') == 'bullet_points':
            personalization_parts.append("Use bullet points for key information")
        elif preferences.get('summary_style') == 'paragraph':
            personalization_parts.append("Use paragraph format for summary")
        
        if personalization_parts:
            prompt += f"\n\nPersonalization instructions: {'. '.join(personalization_parts)}"
        
        return prompt


class AIException(Exception):
    """Custom exception for AI-related errors"""
    pass


# Initialize components
ai_client = AIClient()
embedding_generator = EmbeddingGenerator(ai_client)
prompt_manager = PromptManager()

logger.info("AI utilities initialized successfully")
