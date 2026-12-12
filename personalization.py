"""
Personalization Engine for Gmail AI Summarizer
Advanced user behavior tracking and learning system
"""

import json
import time
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
import logging
from collections import defaultdict, Counter
import sqlalchemy as sa
from sqlalchemy.orm import Session
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans
from sklearm.preprocessing import StandardScaler

import re

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@dataclass
class UserBehavior:
    """Track individual user behavior patterns"""
    user_id: str
    reading_speed: Dict[str, float]  # words per minute by email type
    preferred_times: List[str]       # active hours
    topic_interests: Dict[str, float] # topic -> interest score (0-1)
    response_patterns: Dict[str, str] # email_type -> typical_response_time
    summary_preferences: Dict[str, Any] # format, length, tone preferences

@dataclass
class EmailInteraction:
    """Track how users interact with specific emails"""
    email_id: str
    user_id: str
    time_spent: float  # seconds
    actions_taken: List[str]  # ['read', 'replied', 'forwarded', 'archived', 'deleted']
    summary_helpful: Optional[bool] = None
    custom_actions: List[str] = None



print("Initializing Personalization Engine...")
print("Features:")
print(" - User behavior tracking")  
class PersonalizationEngine:
    """
    Core personalization engine that learns from user behavior
    and adapts summaries accordingly
    """
    
    def __init__(self, db_session: Session):
        self.db = db_session
        self.user_profiles: Dict[str, UserBehavior] = {}
        self.vectorizer = TfidfVectorizer(max_features=100, stop_words='english')
        self.cluster_model = KMeans(n_clusters=5)
        self.behavior_history: Dict[str, List[EmailInteraction]] = defaultdict(list)
        
        # Load existing profiles
        self._load_user_profiles()

    # logger.info("Personalization engine initialized successfully")
    def _load_user_profiles(self):
        """Load user profiles from database"""
        try:
            # This would connect to your actual database
            # For now, we'll initialize empty
            logger.info("Personalization engine initialized")
        except Exception as e:
            logger.error(f"Error loading user profiles: {e}")
    
    def track_email_interaction(self, user_id: str, email_data: Dict[str, Any], 
                              interaction: EmailInteraction):
        """
        Track how a user interacts with an email and learn from it
        
        Args:
            user_id: Unique user identifier
            email_data: Email content and metadata
            interaction: How user interacted with the email
        """
        try:
            # Store interaction
            self.behavior_history[user_id].append(interaction)
            
            # Update user profile
            self._update_user_profile(user_id, email_data, interaction)
            
            # Learn from patterns
            self._analyze_behavior_patterns(user_id)
            
            logger.info(f"Tracked interaction for user {user_id}: {interaction.actions_taken}")
            
        except Exception as e:
            logger.error(f"Error tracking interaction: {e}")
    
    def _update_user_profile(self, user_id: str, email_data: Dict, interaction: EmailInteraction):
        """Update user profile based on new interaction"""
        if user_id not in self.user_profiles:
            self.user_profiles[user_id] = UserBehavior(
                
                user_id=user_id,
                reading_speed={},
                preferred_times=[],
                topic_interests={},
                response_patterns={},
                summary_preferences={'format': 'bullet_points', 'length': 'medium', 'tone': 'professional'}
            )
        
        profile = self.user_profiles[user_id]
        
        # Update reading speed
        self._update_reading_speed(profile, email_data, interaction)
        
        # Update active times
        self._update_preferred_times(profile, interaction)
        
        # Update topic interests
        self._update_topic_interests(profile, email_data, interaction)
        
        # Update response patterns
        self._update_response_patterns(profile, email_data, interaction)
        
        # Update summary preferences based on feedback
        if interaction.summary_helpful is not None:
            self._update_summary_preferences(profile, interaction.summary_helpful)
    
    def _update_reading_speed(self, profile: UserBehavior, email_data: Dict, interaction: EmailInteraction):
        """Calculate and update user's reading speed"""
        if interaction.time_spent > 0 and 'word_count' in email_data:
            words_per_minute = (email_data['word_count'] / interaction.time_spent) * 60
            
            email_type = self._classify_email_type(email_data)
            profile.reading_speed[email_type] = words_per_minute
    
    def _update_preferred_times(self, profile: UserBehavior, interaction: EmailInteraction):
        """Track when user is most active"""
        current_hour = datetime.now().strftime("%H:00")
        profile.preferred_times.append(current_hour)
        
        # Keep only last 100 entries to maintain recent patterns
        if len(profile.preferred_times) > 100:
            profile.preferred_times = profile.preferred_times[-100:]
    
    def _update_topic_interests(self, profile: UserBehavior, email_data: Dict, interaction: EmailInteraction):
        """Update user's topic interests based on engagement"""
        topics = self._extract_topics(email_data)
        engagement_score = self._calculate_engagement_score(interaction)
        
        for topic in topics:
            if topic in profile.topic_interests:
                # Moving average update
                profile.topic_interests[topic] = (
                    profile.topic_interests[topic] * 0.8 + engagement_score * 0.2
                )
            else:
                profile.topic_interests[topic] = engagement_score
        
        # Normalize scores
        self._normalize_topic_scores(profile)
    
    def _update_response_patterns(self, profile: UserBehavior, email_data: Dict, interaction: EmailInteraction):
        """Learn user's typical response patterns"""
        email_type = self._classify_email_type(email_data)
        
        if 'replied' in interaction.actions_taken:
            profile.response_patterns[email_type] = 'quick_response'
        elif interaction.time_spent > 300:  # Spent more than 5 minutes
            profile.response_patterns[email_type] = 'deep_engagement'
        else:
            profile.response_patterns[email_type] = 'skimmed'
    
    def _update_summary_preferences(self, profile: UserBehavior, was_helpful: bool):
        """Adjust summary preferences based on user feedback"""
        if was_helpful:
            # Reinforce current preferences
            profile.summary_preferences['confidence'] = profile.summary_preferences.get('confidence', 0.5) + 0.1
        else:
            # Consider adjusting preferences
            profile.summary_preferences['confidence'] = profile.summary_preferences.get('confidence', 0.5) - 0.1
    
    def _classify_email_type(self, email_data: Dict) -> str:
        """Classify email into categories"""
        subject = email_data.get('subject', '').lower()
        content = email_data.get('content', '').lower()
        
        if any(word in subject + content for word in ['urgent', 'asap', 'important']):
            return 'urgent'
        elif any(word in subject for word in ['meeting', 'call', 'schedule']):
            return 'scheduling'
        elif any(word in subject + content for word in ['report', 'analysis', 'data']):
            return 'analytical'
        elif any(word in subject for word in ['newsletter', 'update', 'digest']):
            return 'news'
        else:
            return 'general'
    
    def _extract_topics(self, email_data: Dict) -> List[str]:
        """Extract key topics from email content"""
        content = email_data.get('content', '')
        subject = email_data.get('subject', '')
        
        # Simple keyword extraction (in production, use proper NLP)
        words = re.findall(r'\b[a-zA-Z]{4,}\b', f"{subject} {content}".lower())
        
        # Filter common words and get most frequent
        common_words = {'please', 'thank', 'hello', 'regards', 'best', 'looking', 'forward'}
        topics = [word for word in words if word not in common_words]
        
        return list(set(topics))[:5]  # Return top 5 unique topics
    
    def _calculate_engagement_score(self, interaction: EmailInteraction) -> float:
        """Calculate how engaged user was with email"""
        score = 0.0
        
        # Time spent (max 0.4 points)
        score += min(interaction.time_spent / 600, 0.4)  # 10 minutes = max
        
        # Actions taken (max 0.6 points)
        action_weights = {
            'replied': 0.3,
            'forwarded': 0.2,
            'archived': 0.1,
            'deleted': -0.1,
            'read': 0.1
        }
        
        for action in interaction.actions_taken:
            score += action_weights.get(action, 0)
        
        return max(0, min(1, score))  # Normalize to 0-1
    
    def _normalize_topic_scores(self, profile: UserBehavior):
        """Normalize topic interest scores to 0-1 range"""
        if profile.topic_interests:
            max_score = max(profile.topic_interests.values())
            if max_score > 0:
                for topic in profile.topic_interests:
                    profile.topic_interests[topic] /= max_score
    
    def _analyze_behavior_patterns(self, user_id: str):
        """Analyze behavior patterns across all interactions"""
        interactions = self.behavior_history.get(user_id, [])
        
        if len(interactions) < 5:  # Need minimum data
            return
        
        # Cluster analysis for behavior patterns
        features = self._extract_behavior_features(interactions)
        
        if len(features) > 10:  # Enough data for clustering
            try:
                clusters = self.cluster_model.fit_predict(features)
                self._update_behavior_clusters(user_id, clusters, interactions)
            except Exception as e:
                logger.warning(f"Clustering failed: {e}")
    
    def _extract_behavior_features(self, interactions: List[EmailInteraction]) -> List[List[float]]:
        """Extract features from interactions for clustering"""
        features = []
        
        for interaction in interactions:
            feature_vector = [
                interaction.time_spent / 60,  # minutes
                len(interaction.actions_taken),
                1.0 if 'replied' in interaction.actions_taken else 0.0,
                1.0 if interaction.summary_helpful else 0.0
            ]
        
            features.append(feature_vector)
        
        return features
    
    def _update_behavior_clusters(self, user_id: str, clusters: np.ndarray, interactions: List[EmailInteraction]):
        """Update behavior clusters and detect patterns"""
        # This would store cluster patterns for future recommendations
        cluster_counts = Counter(clusters)
        dominant_cluster = cluster_counts.most_common(1)[0][0]
        
        logger.info(f"User {user_id} dominant behavior cluster: {dominant_cluster}")
    
    def get_personalized_summary_style(self, user_id: str, email_data: Dict) -> Dict[str, Any]:
        """
        Get personalized summary style based on user preferences and email content
        
        Returns:
            Dict with format, length, focus_areas, and tone
        """
        profile = self.user_profiles.get(user_id)
        
        if not profile:
            return {
                'format': 'bullet_points',
                'length': 'medium',
                'focus_areas': [],
                'tone': 'professional'
            }
        
        # Determine optimal format based on email type and user history
        email_type = self._classify_email_type(email_data)
        
        # Customize based on email type
        if email_type == 'analytical' and profile.reading_speed.get('analytical', 0) > 200:
            format_type = 'detailed_paragraph'
        elif email_type == 'urgent':
            format_type = 'action_items_first'
        else:
            format_type = profile.summary_preferences.get('format', 'bullet_points')
        
        # Determine focus areas based on user interests
        topics = self._extract_topics(email_data)
        user_interests = [topic for topic in topics if profile.topic_interests.get(topic, 0) > 0.7]
        
        return {
            'format': format_type,
            'length': self._get_optimal_length(profile, email_type),
            'focus_areas': user_interests[:3],  # Top 3 interests
            'tone': profile.summary_preferences.get('tone', 'professional'),
            'include_actions': self._should_include_actions(profile, email_type),
            'reading_time_estimate': self._get_reading_time_estimate(profile, email_data)
        }
    
    def _get_optimal_length(self, profile: UserBehavior, email_type: str) -> str:
        """Determine optimal summary length based on user behavior"""
        reading_speed = profile.reading_speed.get(email_type, 150)  # Default 150 wpm
        
        if reading_speed > 250:
            return 'detailed'
        elif reading_speed > 150:
            return 'medium'
        else:
            return 'brief'
    
    def _should_include_actions(self, profile: UserBehavior, email_type: str) -> bool:
        """Determine if action items should be emphasized"""
        response_pattern = profile.response_patterns.get(email_type, '')
        return response_pattern in ['quick_response', 'deep_engagement']
    
    def _get_reading_time_estimate(self, profile: UserBehavior, email_data: Dict) -> str:
        """Provide reading time estimate based on user's speed"""
        word_count = email_data.get('word_count', 0)
        email_type = self._classify_email_type(email_data)
        reading_speed = profile.reading_speed.get(email_type, 150)
        
        if reading_speed > 0:
            minutes = word_count / reading_speed
            if minutes < 1:
                return "Less than 1 min"
            elif minutes < 5:
                return f"{int(minutes)} min"
            else:
                return f"{int(minutes)}+ min"
        
        return "Quick read"
    
    def get_user_insights(self, user_id: str) -> Dict[str, Any]:
        """Get comprehensive insights about user behavior"""
        profile = self.user_profiles.get(user_id)
        
        if not profile:
            return {"error": "No profile data available"}
        
        interactions = self.behavior_history.get(user_id, [])
        
        return {
            "user_id": user_id,
            "total_emails_processed": len(interactions),
            "average_reading_speed": np.mean(list(profile.reading_speed.values())) if profile.reading_speed else 0,
            "top_interests": dict(sorted(profile.topic_interests.items(), 
                                       key=lambda x: x[1], reverse=True)[:5]),
            "preferred_active_hours": self._get_active_hours(profile),
            "summary_preferences": profile.summary_preferences,
            "productivity_score": self._calculate_productivity_score(profile, interactions),
            "recommendations": self._generate_recommendations(profile, interactions)
        }
    
    def _get_active_hours(self, profile: UserBehavior) -> List[str]:
        """Get user's most active hours"""
        hour_counts = Counter(profile.preferred_times)
        return [hour for hour, count in hour_counts.most_common(3)]
    
    def _calculate_productivity_score(self, profile: UserBehavior, interactions: List[EmailInteraction]) -> float:
        """Calculate user's email productivity score"""
        if not interactions:
            return 0.0
        
        engagement_scores = [self._calculate_engagement_score(interaction) 
                           for interaction in interactions]
        
        return np.mean(engagement_scores) * 100  # Scale to 0-100
    
    def _generate_recommendations(self, profile: UserBehavior, interactions: List[EmailInteraction]) -> List[str]:
        """Generate personalized recommendations for the user"""
        recommendations = []
        
        # Analyze response patterns
        quick_responses = sum(1 for pattern in profile.response_patterns.values() 
                            if pattern == 'quick_response')
        
        if quick_responses / len(profile.response_patterns) > 0.7:
            recommendations.append("You respond quickly to emails. Consider batching responses for better focus.")
        
        # Reading speed analysis
        avg_speed = np.mean(list(profile.reading_speed.values())) if profile.reading_speed else 0
        if avg_speed > 250:
            recommendations.append("You read quickly. Try slowing down for important analytical emails.")
        
        # Topic interest recommendations
        top_topics = sorted(profile.topic_interests.items(), key=lambda x: x[1], reverse=True)[:3]
        if top_topics:
            recommendations.append(f"Your top interests: {', '.join([topic for topic, score in top_topics])}")
        
        return recommendations[:3]  # Return top 3 recommendations
    
    def export_user_data(self, user_id: str) -> Dict[str, Any]:
        """Export all user data for portability"""
        profile = self.user_profiles.get(user_id)
        interactions = self.behavior_history.get(user_id, [])
        
        return {
            "profile": profile.__dict__ if profile else {},
            "interaction_count": len(interactions),
            "export_date": datetime.now().isoformat(),
            "insights": self.get_user_insights(user_id)
        }


# Utility functions for easy integration
def create_personalization_engine(db_session: Session) -> PersonalizationEngine:
    """Factory function to create personalization engine"""
    return PersonalizationEngine(db_session)


def track_user_interaction(engine: PersonalizationEngine, user_id: str, 
                         email_data: Dict, actions: List[str], 
                         time_spent: float, summary_helpful: bool = None):
    """Convenience function to track user interactions"""
    interaction = EmailInteraction(
        email_id=email_data.get('id', 'unknown'),
        user_id=user_id,
        time_spent=time_spent,
        actions_taken=actions,
        summary_helpful=summary_helpful
    )
    
    engine.track_email_interaction(user_id, email_data, interaction)


if __name__ == "__main__":
    # Example usage
    print("Personalization Engine Ready!")
    print("Features:")
    print(" User behavior tracking")
    print(" Adaptive summary personalization") 
    print(" Topic interest learning")
    print(" Productivity insights")
    print(" Recommendation engine")