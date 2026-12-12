"""
Learning Utilities for Gmail AI Summarizer

Core self-learning system with feedback processing, behavior tracking,
and adaptive personalization for continuous improvement.
"""
import os
import redis
import json
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Tuple
from collections import defaultdict, deque
import numpy as np
from sklearn.cluster import DBSCAN
from sklearn.feature_extraction.text import TfidfVectorizer
import redis
import hashlib
from dataclasses import dataclass, asdict
from enum import Enum
import asyncio

logger = logging.getLogger(__name__)

class LearningEventType(Enum):
    """Types of learning events"""
    SUMMARY_VIEW = "summary_view"
    SUMMARY_EDIT = "summary_edit"
    SUMMARY_RATE = "summary_rate"
    EMAIL_OPEN = "email_open"
    EMAIL_REPLY = "email_reply"
    EMAIL_DELETE = "email_delete"
    EMAIL_ARCHIVE = "email_archive"
    TOPIC_INTEREST = "topic_interest"
    TOPIC_AVOID = "topic_avoid"
    FEEDBACK_EXPLICIT = "feedback_explicit"

@dataclass
class LearningEvent:
    """Structured learning event"""
    event_type: LearningEventType
    user_id: str
    timestamp: datetime
    metadata: Dict[str, Any]
    confidence: float = 1.0
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for storage"""
        data = asdict(self)
        data['event_type'] = self.event_type.value
        data['timestamp'] = self.timestamp.isoformat()
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'LearningEvent':
        """Create from dictionary"""
        data['event_type'] = LearningEventType(data['event_type'])
        data['timestamp'] = datetime.fromisoformat(data['timestamp'])
        return cls(**data)

class LearningTracker:
    """
    Advanced learning tracker for user behavior and feedback analysis
    """
    
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self.learning_window = timedelta(days=30)  # Learning window
        self.min_events_for_learning = 10
        self.decay_factor = 0.95  # Daily decay for older events
        
    async def track_event(self, event: LearningEvent) -> bool:
        """
        Track a learning event with full context
        
        Args:
            event: Learning event to track
            
        Returns:
            Success status
        """
        try:
            # Store event in Redis sorted set (by timestamp)
            event_key = f"learning_events:{event.user_id}"
            event_data = event.to_dict()
            
            # Use timestamp as score for sorting
            score = event.timestamp.timestamp()
            
            # Store event data in hash
            event_id = hashlib.md5(
                f"{event.user_id}:{event.timestamp.isoformat()}:{event.event_type.value}".encode()
            ).hexdigest()
            
            pipeline = self.redis.pipeline()
            pipeline.zadd(event_key, {event_id: score})
            pipeline.hset(f"learning_event_data:{event.user_id}", event_id, json.dumps(event_data))
            pipeline.expire(event_key, int(self.learning_window.total_seconds()))
            pipeline.expire(f"learning_event_data:{event.user_id}", int(self.learning_window.total_seconds()))
            
            await asyncio.get_event_loop().run_in_executor(None, pipeline.execute)
            
            # Trigger learning update if enough events
            event_count = await self._get_event_count(event.user_id)
            if event_count >= self.min_events_for_learning:
                asyncio.create_task(self._update_learning_models(event.user_id))
            
            logger.info(f"Tracked {event.event_type.value} for user {event.user_id}")
            return True
            
        except Exception as e:
            logger.error(f"Event tracking failed: {str(e)}")
            return False
    
    async def _get_event_count(self, user_id: str) -> int:
        """Get count of recent learning events"""
        try:
            event_key = f"learning_events:{user_id}"
            count = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.zcard(event_key)
            )
            return count
        except Exception as e:
            logger.warning(f"Event count check failed: {str(e)}")
            return 0
    
    async def get_recent_events(self, user_id: str, hours: int = 24) -> List[LearningEvent]:
        """
        Get recent learning events within time window
        
        Args:
            user_id: User identifier
            hours: Time window in hours
            
        Returns:
            List of learning events
        """
        try:
            event_key = f"learning_events:{user_id}"
            data_key = f"learning_event_data:{user_id}"
            
            # Calculate time range
            min_time = datetime.now().timestamp() - (hours * 3600)
            
            # Get event IDs from sorted set
            event_ids = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.zrangebyscore(event_key, min_time, '+inf')
            )
            
            # Get event data
            events = []
            for event_id in event_ids:
                event_data = await asyncio.get_event_loop().run_in_executor(
                    None, lambda eid=event_id: self.redis.hget(data_key, eid)
                )
                if event_data:
                    try:
                        event_dict = json.loads(event_data)
                        events.append(LearningEvent.from_dict(event_dict))
                    except (json.JSONDecodeError, KeyError) as e:
                        logger.warning(f"Failed to parse event data: {str(e)}")
            
            return events
            
        except Exception as e:
            logger.error(f"Failed to get recent events: {str(e)}")
            return []
    
    async def _update_learning_models(self, user_id: str) -> None:
        """
        Update learning models based on recent events
        
        Args:
            user_id: User identifier
        """
        try:
            events = await self.get_recent_events(user_id, hours=72)  # 3 days for model updates
            
            if len(events) < 5:  # Minimum events for meaningful learning
                return
            
            # Extract features for different learning aspects
            summary_preferences = await self._learn_summary_preferences(events)
            topic_interests = await self._learn_topic_interests(events)
            reading_patterns = await self._learn_reading_patterns(events)
            priority_patterns = await self._learn_priority_patterns(events)
            
            # Update user learning profile
            learning_profile = {
                'summary_preferences': summary_preferences,
                'topic_interests': topic_interests,
                'reading_patterns': reading_patterns,
                'priority_patterns': priority_patterns,
                'last_learning_update': datetime.now().isoformat(),
                'learning_confidence': self._calculate_learning_confidence(events)
            }
            
            # Store updated profile
            profile_key = f"learning_profile:{user_id}"
            await asyncio.get_event_loop().run_in_executor(
                None, 
                lambda: self.redis.setex(
                    profile_key,
                    int(self.learning_window.total_seconds()),
                    json.dumps(learning_profile)
                )
            )
            
            logger.info(f"Updated learning models for user {user_id}")
            
        except Exception as e:
            logger.error(f"Learning model update failed: {str(e)}")
    
    async def _learn_summary_preferences(self, events: List[LearningEvent]) -> Dict[str, Any]:
        """Learn user preferences for summary style and content"""
        preferences = {
            'preferred_length': 'medium',  # short, medium, detailed
            'preferred_format': 'bullet_points',  # bullet_points, paragraph, mixed
            'key_point_count': 3,
            'include_actions': True,
            'include_deadlines': True,
            'confidence': 0.5
        }
        
        try:
            # Analyze summary interaction events
            summary_events = [e for e in events if e.event_type in [
                LearningEventType.SUMMARY_VIEW,
                LearningEventType.SUMMARY_EDIT,
                LearningEventType.SUMMARY_RATE
            ]]
            
            if not summary_events:
                return preferences
            
            # Track edit patterns to infer preferences
            edits = [e for e in summary_events if e.event_type == LearningEventType.SUMMARY_EDIT]
            if edits:
                # Analyze what users typically edit
                preferences['confidence'] = min(0.9, preferences['confidence'] + 0.1 * len(edits))
            
            # Analyze rating patterns
            ratings = [e for e in summary_events if e.event_type == LearningEventType.SUMMARY_RATE]
            if ratings:
                avg_rating = np.mean([e.metadata.get('rating', 3) for e in ratings])
                if avg_rating > 4:
                    preferences['confidence'] = min(0.95, preferences['confidence'] + 0.2)
            
            return preferences
            
        except Exception as e:
            logger.warning(f"Summary preference learning failed: {str(e)}")
            return preferences
    
    async def _learn_topic_interests(self, events: List[LearningEvent]) -> Dict[str, Any]:
        """Learn user topic interests and aversions"""
        interests = {
            'preferred_topics': [],
            'avoided_topics': [],
            'topic_weights': {},
            'confidence': 0.5
        }
        
        try:
            # Extract topics from email interactions
            email_events = [e for e in events if e.event_type in [
                LearningEventType.EMAIL_OPEN,
                LearningEventType.EMAIL_REPLY,
                LearningEventType.EMAIL_DELETE,
                LearningEventType.TOPIC_INTEREST,
                LearningEventType.TOPIC_AVOID
            ]]
            
            topic_engagement = defaultdict(float)
            topic_avoidance = defaultdict(float)
            
            for event in email_events:
                topics = event.metadata.get('topics', [])
                if not topics:
                    continue
                
                # Weight by event type and recency
                weight = self._calculate_event_weight(event)
                
                if event.event_type in [LearningEventType.EMAIL_OPEN, LearningEventType.EMAIL_REPLY, LearningEventType.TOPIC_INTEREST]:
                    for topic in topics:
                        topic_engagement[topic] += weight
                elif event.event_type in [LearningEventType.EMAIL_DELETE, LearningEventType.TOPIC_AVOID]:
                    for topic in topics:
                        topic_avoidance[topic] += weight
            
            # Normalize and select significant topics
            if topic_engagement:
                max_engagement = max(topic_engagement.values())
                interests['preferred_topics'] = [
                    topic for topic, score in topic_engagement.items()
                    if score >= max_engagement * 0.3  # At least 30% of max engagement
                ]
            
            if topic_avoidance:
                max_avoidance = max(topic_avoidance.values())
                interests['avoided_topics'] = [
                    topic for topic, score in topic_avoidance.items()
                    if score >= max_avoidance * 0.3  # At least 30% of max avoidance
                ]
            
            # Calculate confidence based on data quality
            total_events = len(email_events)
            if total_events > 10:
                interests['confidence'] = min(0.9, 0.5 + (total_events * 0.04))
            
            return interests
            
        except Exception as e:
            logger.warning(f"Topic interest learning failed: {str(e)}")
            return interests
    
    async def _learn_reading_patterns(self, events: List[LearningEvent]) -> Dict[str, Any]:
        """Learn user reading habits and patterns"""
        patterns = {
            'preferred_reading_times': [],
            'average_read_duration': 0,
            'reading_speed': 'medium',  # slow, medium, fast
            'attention_span': 'medium',  # short, medium, long
            'confidence': 0.5
        }
        
        try:
            # Analyze email open events for timing patterns
            open_events = [e for e in events if e.event_type == LearningEventType.EMAIL_OPEN]
            
            if not open_events:
                return patterns
            
            # Extract reading times (hour of day)
            reading_hours = [e.timestamp.hour for e in open_events]
            
            if reading_hours:
                # Find peak reading hours (clustering)
                hour_counts = np.bincount(reading_hours, minlength=24)
                peak_hours = np.where(hour_counts >= np.max(hour_counts) * 0.7)[0]
                patterns['preferred_reading_times'] = peak_hours.tolist()
            
            # Analyze read durations if available
            durations = []
            for event in open_events:
                duration = event.metadata.get('read_duration')
                if duration:
                    durations.append(duration)
            
            if durations:
                patterns['average_read_duration'] = np.mean(durations)
                avg_duration = patterns['average_read_duration']
                
                if avg_duration < 30:  # seconds
                    patterns['reading_speed'] = 'fast'
                    patterns['attention_span'] = 'short'
                elif avg_duration > 120:
                    patterns['reading_speed'] = 'slow'
                    patterns['attention_span'] = 'long'
            
            patterns['confidence'] = min(0.8, 0.5 + (len(open_events) * 0.03))
            
            return patterns
            
        except Exception as e:
            logger.warning(f"Reading pattern learning failed: {str(e)}")
            return patterns
    
    async def _learn_priority_patterns(self, events: List[LearningEvent]) -> Dict[str, Any]:
        """Learn how user prioritizes different types of emails"""
        patterns = {
            'priority_weights': {},
            'urgent_indicators': [],
            'deferred_categories': [],
            'confidence': 0.5
        }
        
        try:
            # Analyze response patterns for priority inference
            reply_events = [e for e in events if e.event_type == LearningEventType.EMAIL_REPLY]
            delete_events = [e for e in events if e.event_type == LearningEventType.EMAIL_DELETE]
            
            category_response_time = defaultdict(list)
            category_engagement = defaultdict(int)
            
            for event in reply_events + delete_events:
                category = event.metadata.get('category', 'unknown')
                priority = event.metadata.get('priority', 'medium')
                
                # Track response time for replies
                if event.event_type == LearningEventType.EMAIL_REPLY:
                    received_time = event.metadata.get('email_received_time')
                    if received_time:
                        try:
                            received_dt = datetime.fromisoformat(received_time)
                            response_time = (event.timestamp - received_dt).total_seconds() / 3600  # hours
                            category_response_time[category].append(response_time)
                        except (ValueError, TypeError):
                            pass
                
                # Track engagement count
                category_engagement[category] += 1
            
            # Calculate average response times and weights
            for category, times in category_response_time.items():
                if times:
                    avg_time = np.mean(times)
                    # Lower response time = higher priority
                    weight = max(0.1, 1.0 / (avg_time + 1))
                    patterns['priority_weights'][category] = weight
            
            # Identify deferred categories (high delete rate, low reply rate)
            total_events_by_category = defaultdict(int)
            reply_events_by_category = defaultdict(int)
            
            for event in events:
                if event.event_type in [LearningEventType.EMAIL_REPLY, LearningEventType.EMAIL_DELETE]:
                    category = event.metadata.get('category', 'unknown')
                    total_events_by_category[category] += 1
                    if event.event_type == LearningEventType.EMAIL_REPLY:
                        reply_events_by_category[category] += 1
            
            for category, total in total_events_by_category.items():
                reply_rate = reply_events_by_category[category] / total if total > 0 else 0
                if reply_rate < 0.1 and total > 3:  # Low reply rate with sufficient data
                    patterns['deferred_categories'].append(category)
            
            patterns['confidence'] = min(0.8, 0.5 + (len(reply_events) * 0.05))
            
            return patterns
            
        except Exception as e:
            logger.warning(f"Priority pattern learning failed: {str(e)}")
            return patterns
    
    def _calculate_event_weight(self, event: LearningEvent) -> float:
        """Calculate weight for learning event based on recency and type"""
        # Recency decay (events from last 24 hours get full weight)
        hours_ago = (datetime.now() - event.timestamp).total_seconds() / 3600
        recency_weight = max(0.1, 1.0 - (hours_ago / 168))  # Linear decay over 1 week
        
        # Event type weights
        type_weights = {
            LearningEventType.SUMMARY_EDIT: 2.0,  # Explicit feedback
            LearningEventType.SUMMARY_RATE: 1.5,  # Explicit rating
            LearningEventType.FEEDBACK_EXPLICIT: 3.0,  # Direct feedback
            LearningEventType.TOPIC_INTEREST: 1.8,  # Explicit topic interest
            LearningEventType.TOPIC_AVOID: 1.8,    # Explicit topic avoidance
            LearningEventType.EMAIL_REPLY: 1.2,    # High engagement
            LearningEventType.EMAIL_OPEN: 1.0,     # Basic engagement
            LearningEventType.EMAIL_DELETE: 0.8,   # Negative signal
            LearningEventType.EMAIL_ARCHIVE: 0.9,  # Neutral signal
            LearningEventType.SUMMARY_VIEW: 0.7    # Low signal
        }
        
        type_weight = type_weights.get(event.event_type, 1.0)
        
        return recency_weight * type_weight * event.confidence
    
    def _calculate_learning_confidence(self, events: List[LearningEvent]) -> float:
        """Calculate overall confidence in learning based on event quality and quantity"""
        if not events:
            return 0.0
        
        # Weight by event type and recency
        total_weight = sum(self._calculate_event_weight(event) for event in events)
        
        # Normalize to 0-1 scale (empirical scaling)
        confidence = min(0.95, total_weight / (len(events) * 2))
        
        return max(0.1, confidence)  # Minimum 10% confidence
    
    async def get_learning_profile(self, user_id: str) -> Dict[str, Any]:
        """
        Get current learning profile for user
        
        Args:
            user_id: User identifier
            
        Returns:
            Learning profile data
        """
        try:
            profile_key = f"learning_profile:{user_id}"
            profile_data = await asyncio.get_event_loop().run_in_executor(
                None, lambda: self.redis.get(profile_key)
            )
            
            if profile_data:
                return json.loads(profile_data)
            
            # Return default profile if none exists
            return {
                'summary_preferences': {'confidence': 0.1},
                'topic_interests': {'confidence': 0.1},
                'reading_patterns': {'confidence': 0.1},
                'priority_patterns': {'confidence': 0.1},
                'last_learning_update': None,
                'learning_confidence': 0.1
            }
            
        except Exception as e:
            logger.error(f"Failed to get learning profile: {str(e)}")
            return {'learning_confidence': 0.0}

class FeedbackProcessor:
    """
    Advanced feedback processing for explicit and implicit user feedback
    """
    
    def __init__(self, learning_tracker: LearningTracker):
        self.learning_tracker = learning_tracker
    
    async def process_explicit_feedback(self, user_id: str, feedback_data: Dict[str, Any]) -> bool:
        """
        Process explicit user feedback
        
        Args:
            user_id: User identifier
            feedback_data: Feedback data including type, target, and rating
            
        Returns:
            Success status
        """
        try:
            feedback_type = feedback_data.get('type')
            target_id = feedback_data.get('target_id')
            rating = feedback_data.get('rating')
            comments = feedback_data.get('comments', '')
            
            event = LearningEvent(
                event_type=LearningEventType.FEEDBACK_EXPLICIT,
                user_id=user_id,
                timestamp=datetime.now(),
                metadata={
                    'feedback_type': feedback_type,
                    'target_id': target_id,
                    'rating': rating,
                    'comments': comments,
                    'topics': feedback_data.get('topics', [])
                },
                confidence=1.0  # Explicit feedback has high confidence
            )
            
            return await self.learning_tracker.track_event(event)
            
        except Exception as e:
            logger.error(f"Explicit feedback processing failed: {str(e)}")
            return False
    
    async def process_implicit_feedback(self, user_id: str, action: str, context: Dict[str, Any]) -> bool:
        """
        Process implicit feedback from user actions
        
        Args:
            user_id: User identifier
            action: User action type
            context: Action context data
            
        Returns:
            Success status
        """
        try:
            # Map actions to learning event types
            action_mapping = {
                'view_summary': LearningEventType.SUMMARY_VIEW,
                'edit_summary': LearningEventType.SUMMARY_EDIT,
                'rate_summary': LearningEventType.SUMMARY_RATE,
                'open_email': LearningEventType.EMAIL_OPEN,
                'reply_email': LearningEventType.EMAIL_REPLY,
                'delete_email': LearningEventType.EMAIL_DELETE,
                'archive_email': LearningEventType.EMAIL_ARCHIVE
            }
            
            event_type = action_mapping.get(action)
            if not event_type:
                logger.warning(f"Unknown action type: {action}")
                return False
            
            # Calculate confidence based on action context
            confidence = self._calculate_implicit_confidence(action, context)
            
            event = LearningEvent(
                event_type=event_type,
                user_id=user_id,
                timestamp=datetime.now(),
                metadata=context,
                confidence=confidence
            )
            
            return await self.learning_tracker.track_event(event)
            
        except Exception as e:
            logger.error(f"Implicit feedback processing failed: {str(e)}")
            return False
    
    def _calculate_implicit_confidence(self, action: str, context: Dict[str, Any]) -> float:
        """Calculate confidence score for implicit feedback"""
        base_confidence = {
            'view_summary': 0.3,
            'edit_summary': 0.8,
            'rate_summary': 0.9,
            'open_email': 0.4,
            'reply_email': 0.7,
            'delete_email': 0.6,
            'archive_email': 0.5
        }.get(action, 0.5)
        
        # Adjust based on context
        adjustments = 0.0
        
        # Duration-based adjustments
        if 'duration' in context:
            duration = context['duration']
            if duration > 60:  # Longer engagement = higher confidence
                adjustments += 0.2
            elif duration < 5:  # Very short = lower confidence
                adjustments -= 0.1
        
        # Completeness adjustments
        if 'completeness' in context:
            completeness = context['completeness']
            adjustments += (completeness - 0.5) * 0.2  # Scale adjustment
        
        return max(0.1, min(1.0, base_confidence + adjustments))
    
    async def analyze_feedback_patterns(self, user_id: str) -> Dict[str, Any]:
        """
        Analyze feedback patterns for insights
        
        Args:
            user_id: User identifier
            
        Returns:
            Analysis results
        """
        try:
            events = await self.learning_tracker.get_recent_events(user_id, hours=168)  # 1 week
            
            analysis = {
                'feedback_quality': 0.0,
                'consistency_score': 0.0,
                'improvement_areas': [],
                'strengths': [],
                'recommendations': []
            }
            
            if not events:
                return analysis
            
            # Calculate feedback quality (mix of explicit and high-confidence implicit)
            explicit_events = [e for e in events if e.event_type == LearningEventType.FEEDBACK_EXPLICIT]
            high_confidence_events = [e for e in events if e.confidence > 0.7]
            
            total_quality_events = len(explicit_events) + len(high_confidence_events)
            analysis['feedback_quality'] = min(1.0, total_quality_events / len(events))
            
            # Calculate consistency (similar feedback across similar contexts)
            consistency_score = self._calculate_consistency_score(events)
            analysis['consistency_score'] = consistency_score
            
            # Identify improvement areas based on negative feedback patterns
            analysis['improvement_areas'] = self._identify_improvement_areas(events)
            
            # Identify strengths based on positive feedback
            analysis['strengths'] = self._identify_strengths(events)
            
            # Generate recommendations
            analysis['recommendations'] = self._generate_recommendations(analysis)
            
            return analysis
            
        except Exception as e:
            logger.error(f"Feedback pattern analysis failed: {str(e)}")
            return {}
    
    def _calculate_consistency_score(self, events: List[LearningEvent]) -> float:
        """Calculate consistency of user feedback patterns"""
        if len(events) < 3:
            return 0.5  # Neutral for small sample
        
        # Group events by similar context and check for consistent behavior
        # This is a simplified implementation
        similar_events = 0
        total_comparisons = 0
        
        for i, event1 in enumerate(events):
            for event2 in events[i+1:]:
                if self._are_events_similar(event1, event2):
                    total_comparisons += 1
                    if self._are_responses_consistent(event1, event2):
                        similar_events += 1
        
        if total_comparisons == 0:
            return 0.5
        
        return similar_events / total_comparisons
    
    def _are_events_similar(self, event1: LearningEvent, event2: LearningEvent) -> bool:
        """Check if two events have similar context"""
        # Compare key metadata fields
        similar_fields = 0
        total_fields = 0
        
        for field in ['category', 'priority', 'topics']:
            if field in event1.metadata and field in event2.metadata:
                total_fields += 1
                if event1.metadata[field] == event2.metadata[field]:
                    similar_fields += 1
        
        return similar_fields / total_fields > 0.7 if total_fields > 0 else False
    
    def _are_responses_consistent(self, event1: LearningEvent, event2: LearningEvent) -> bool:
        """Check if responses to similar events are consistent"""
        # For now, simple check based on event type patterns
        # This could be enhanced with more sophisticated analysis
        return event1.event_type == event2.event_type
    
    def _identify_improvement_areas(self, events: List[LearningEvent]) -> List[str]:
        """Identify areas needing improvement based on feedback"""
        improvement_areas = []
        
        # Analyze negative signals
        delete_events = [e for e in events if e.event_type == LearningEventType.EMAIL_DELETE]
        low_ratings = [e for e in events if e.event_type == LearningEventType.SUMMARY_RATE and e.metadata.get('rating', 5) < 3]
        
        if len(delete_events) > len(events) * 0.3:  # High delete rate
            improvement_areas.append("Email relevance filtering")
        
        if low_ratings:
            improvement_areas.append("Summary accuracy and relevance")
        
        # Topic-based analysis
        avoided_topics = set()
        for event in events:
            if event.event_type in [LearningEventType.EMAIL_DELETE, LearningEventType.TOPIC_AVOID]:
                topics = event.metadata.get('topics', [])
                avoided_topics.update(topics)
        
        if avoided_topics:
            improvement_areas.append(f"Better filtering for topics: {', '.join(list(avoided_topics)[:3])}")
        
        return improvement_areas[:3]  # Limit to top 3
    
    def _identify_strengths(self, events: List[LearningEvent]) -> List[str]:
        """Identify strengths based on positive feedback"""
        strengths = []
        
        # Analyze positive signals
        reply_events = [e for e in events if e.event_type == LearningEventType.EMAIL_REPLY]
        high_ratings = [e for e in events if e.event_type == LearningEventType.SUMMARY_RATE and e.metadata.get('rating', 5) >= 4]
        
        if len(reply_events) > len(events) * 0.2:  # Good engagement
            strengths.append("High email engagement")
        
        if high_ratings:
            strengths.append("Satisfactory summary quality")
        
        # Topic engagement analysis
        engaged_topics = set()
        for event in events:
            if event.event_type in [LearningEventType.EMAIL_REPLY, LearningEventType.TOPIC_INTEREST]:
                topics = event.metadata.get('topics', [])
                engaged_topics.update(topics)
        
        if engaged_topics:
            strengths.append(f"Strong interest in: {', '.join(list(engaged_topics)[:2])}")
        
        return strengths[:3]  # Limit to top 3
    
    def _generate_recommendations(self, analysis: Dict[str, Any]) -> List[str]:
        """Generate recommendations based on analysis"""
        recommendations = []
        
        if analysis['feedback_quality'] < 0.3:
            recommendations.append("Provide more explicit feedback for better personalization")
        
        if analysis['consistency_score'] < 0.6:
            recommendations.append("Your preferences seem varied - system will adapt as patterns emerge")
        
        if analysis['improvement_areas']:
            for area in analysis['improvement_areas']:
                recommendations.append(f"Focus on improving: {area}")
        
        if not recommendations:
            recommendations.append("Continue using the system - learning is progressing well")
        
        return recommendations[:3]

class KnowledgeExtractor:
    """
    Advanced knowledge extraction from user behavior and email patterns
    """
    
    def __init__(self, learning_tracker: LearningTracker):
        self.learning_tracker = learning_tracker
    
    async def extract_knowledge_insights(self, user_id: str) -> Dict[str, Any]:
        """
        Extract knowledge insights from user behavior
        
        Args:
            user_id: User identifier
            
        Returns:
            Knowledge insights
        """
        try:
            events = await self.learning_tracker.get_recent_events(user_id, hours=720)  # 30 days
            
            insights = {
                'key_relationships': [],
                'important_projects': [],
                'work_patterns': {},
                'communication_style': 'balanced',
                'knowledge_gaps': [],
                'insight_confidence': 0.0
            }
            
            if len(events) < 20:  # Minimum events for meaningful insights
                return insights
            
            # Extract relationship patterns
            insights['key_relationships'] = await self._extract_relationships(events)
            
            # Extract project/work patterns
            insights['important_projects'] = await self._extract_projects(events)
            
            # Analyze work patterns
            insights['work_patterns'] = await self._analyze_work_patterns(events)
            
            # Analyze communication style
            insights['communication_style'] = await self._analyze_communication_style(events)
            
            # Identify knowledge gaps
            insights['knowledge_gaps'] = await self._identify_knowledge_gaps(events)
            
            # Calculate overall confidence
            insights['insight_confidence'] = self._calculate_insight_confidence(insights, events)
            
            return insights
            
        except Exception as e:
            logger.error(f"Knowledge extraction failed: {str(e)}")
            return {}
    
    async def _extract_relationships(self, events: List[LearningEvent]) -> List[Dict[str, Any]]:
        """Extract key relationships from communication patterns"""
        relationships = []
        
        try:
            # Analyze communication patterns with different senders
            sender_engagement = defaultdict(int)
            sender_response_time = defaultdict(list)
            
            for event in events:
                if event.event_type == LearningEventType.EMAIL_REPLY:
                    sender = event.metadata.get('sender')
                    if sender:
                        sender_engagement[sender] += 1
                        
                        # Calculate response time
                        received_time = event.metadata.get('email_received_time')
                        if received_time:
                            try:
                                received_dt = datetime.fromisoformat(received_time)
                                response_time = (event.timestamp - received_dt).total_seconds() / 3600
                                sender_response_time[sender].append(response_time)
                            except (ValueError, TypeError):
                                pass
            
            # Identify key relationships
            for sender, engagement in sender_engagement.items():
                if engagement >= 3:  # Minimum interactions
                    avg_response_time = np.mean(sender_response_time[sender]) if sender_response_time[sender] else 24
                    
                    relationship = {
                        'person': sender,
                        'engagement_score': min(1.0, engagement / 10),  # Normalize
                        'avg_response_hours': avg_response_time,
                        'relationship_type': self._classify_relationship_type(engagement, avg_response_time)
                    }
                    
                    relationships.append(relationship)
            
            # Sort by engagement score
            relationships.sort(key=lambda x: x['engagement_score'], reverse=True)
            
            return relationships[:10]  # Top 10 relationships
            
        except Exception as e:
            logger.warning(f"Relationship extraction failed: {str(e)}")
            return []
    
    async def _extract_projects(self, events: List[LearningEvent]) -> List[Dict[str, Any]]:
        """Extract important projects from email content"""
        projects = []
        
        try:
            # Extract project mentions from email metadata
            project_mentions = defaultdict(int)
            project_recency = defaultdict(list)
            
            for event in events:
                projects_in_event = event.metadata.get('projects', [])
                for project in projects_in_event:
                    project_mentions[project] += 1
                    project_recency[project].append(event.timestamp)
            
            # Calculate project importance scores
            for project, mentions in project_mentions.items():
                if mentions >= 2:  # Minimum mentions
                    recency_days = [(datetime.now() - max(project_recency[project])).days]
                    recency_score = max(0, 1 - (recency_days[0] / 30))  # Decay over 30 days
                    
                    importance = (mentions / len(events)) * recency_score
                    
                    if importance > 0.05:  # Significance threshold
                        projects.append({
                            'name': project,
                            'mention_count': mentions,
                            'importance_score': importance,
                            'last_mentioned': max(project_recency[project]).isoformat()
                        })
            
            projects.sort(key=lambda x: x['importance_score'], reverse=True)
            return projects[:5]  # Top 5 projects
            
        except Exception as e:
            logger.warning(f"Project extraction failed: {str(e)}")
            return []
    
    async def _analyze_work_patterns(self, events: List[LearningEvent]) -> Dict[str, Any]:
        """Analyze work patterns and habits"""
        patterns = {
            'productive_hours': [],
            'meeting_patterns': [],
            'focus_time_blocks': [],
            'communication_peaks': []
        }
        
        try:
            # Extract timing patterns from email interactions
            event_hours = [e.timestamp.hour for e in events]
            
            if event_hours:
                # Find productive hours (clustering of email activity)
                hour_counts = np.bincount(event_hours, minlength=24)
                productive_threshold = np.mean(hour_counts) + np.std(hour_counts)
                patterns['productive_hours'] = np.where(hour_counts > productive_threshold)[0].tolist()
            
            # Analyze response time patterns
            reply_events = [e for e in events if e.event_type == LearningEventType.EMAIL_REPLY]
            if reply_events:
                reply_hours = [e.timestamp.hour for e in reply_events]
                patterns['communication_peaks'] = np.bincount(reply_hours, minlength=24).argmax()
            
            return patterns
            
        except Exception as e:
            logger.warning(f"Work pattern analysis failed: {str(e)}")
            return patterns
    
    async def _analyze_communication_style(self, events: List[LearningEvent]) -> str:
        """Analyze user's communication style"""
        try:
            reply_events = [e for e in events if e.event_type == LearningEventType.EMAIL_REPLY]
            
            if not reply_events:
                return 'balanced'
            
            # Analyze response timing patterns
            response_times = []
            for event in reply_events:
                received_time = event.metadata.get('email_received_time')
                if received_time:
                    try:
                        received_dt = datetime.fromisoformat(received_time)
                        response_time = (event.timestamp - received_dt).total_seconds() / 3600
                        response_times.append(response_time)
                    except (ValueError, TypeError):
                        pass
            
            if not response_times:
                return 'balanced'
            
            avg_response_time = np.mean(response_times)
            
            if avg_response_time < 2:
                return 'responsive'
            elif avg_response_time > 24:
                return 'deliberate'
            else:
                return 'balanced'
                
        except Exception as e:
            logger.warning(f"Communication style analysis failed: {str(e)}")
            return 'balanced'
    
    async def _identify_knowledge_gaps(self, events: List[LearningEvent]) -> List[str]:
        """Identify potential knowledge gaps"""
        gaps = []
        
        try:
            # Analyze topics with low engagement but high frequency
            topic_engagement = defaultdict(int)
            topic_frequency = defaultdict(int)
            
            for event in events:
                topics = event.metadata.get('topics', [])
                for topic in topics:
                    topic_frequency[topic] += 1
                    
                    # Only count engagement for certain event types
                    if event.event_type in [LearningEventType.EMAIL_REPLY, LearningEventType.EMAIL_OPEN]:
                        topic_engagement[topic] += 1
            
            # Identify gaps (high frequency, low engagement)
            for topic, freq in topic_frequency.items():
                engagement = topic_engagement.get(topic, 0)
                engagement_ratio = engagement / freq if freq > 0 else 0
                
                if freq >= 3 and engagement_ratio < 0.3:  # High frequency, low engagement
                    gaps.append(f"Low engagement with topic: {topic}")
            
            return gaps[:3]  # Top 3 gaps
            
        except Exception as e:
            logger.warning(f"Knowledge gap identification failed: {str(e)}")
            return []
    
    def _classify_relationship_type(self, engagement: int, response_time: float) -> str:
        """Classify relationship type based on engagement patterns"""
        if engagement > 5 and response_time < 4:
            return 'close_collaborator'
        elif engagement > 2 and response_time < 8:
            return 'frequent_contact'
        elif response_time < 2:
            return 'urgent_contact'
        else:
            return 'occasional_contact'
    
    def _calculate_insight_confidence(self, insights: Dict[str, Any], events: List[LearningEvent]) -> float:
        """Calculate confidence in extracted insights"""
        if not events:
            return 0.0
        
        # Base confidence on data quantity and insight quality
        base_confidence = min(0.8, len(events) / 100)  # Scale with event count
        
        # Boost for meaningful insights
        meaningful_insights = 0
        if insights['key_relationships']:
            meaningful_insights += 1
        if insights['important_projects']:
            meaningful_insights += 1
        if insights['work_patterns']:
            meaningful_insights += 1
        
        insight_boost = meaningful_insights * 0.1
        
        return min(0.95, base_confidence + insight_boost)

# Initialize components
redis_client = redis.from_url(os.getenv('REDIS_URL', 'redis://localhost:6379'))
learning_tracker = LearningTracker(redis_client)
feedback_processor = FeedbackProcessor(learning_tracker)
knowledge_extractor = KnowledgeExtractor(learning_tracker)

logger.info("Learning utilities initialized successfully")