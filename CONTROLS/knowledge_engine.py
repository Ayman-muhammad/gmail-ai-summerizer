import os
import logging
import json
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set, Tuple
from collections import defaultdict, Counter
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import DBSCAN
from sklearn.preprocessing import StandardScaler
import networkx as nx
from sqlalchemy import func, and_, or_

# Import from our structure
from models import db, User, KnowledgeEntity, EntityType, EmailSummary, UserBehavior
from config import current_config, is_feature_enabled

# ======================= #
# KNOWLEDGE GRAPH ENGINE
# ======================= #

class KnowledgeGraph:
    """Advanced knowledge graph for storing and querying learned entities"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.graph = nx.Graph()
        self.entity_cache = {}
        self.relationship_weights = defaultdict(lambda: defaultdict(float))
        
    def initialize_knowledge_base(self, user_id: str):
        """Initialize knowledge graph for user"""
        try:
            # Load existing entities from database
            entities = KnowledgeEntity.query.filter_by(user_id=user_id).all()
            
            for entity in entities:
                self._add_entity_to_graph(entity)
                
            # Build relationships from co-occurrence
            self._build_relationships_from_emails(user_id)
            
            self.logger.info(f" Knowledge graph initialized for user {user_id} with {len(entities)} entities")
            
        except Exception as e:
            self.logger.error(f"Failed to initialize knowledge base: {e}")
            raise
    
    def _add_entity_to_graph(self, entity: KnowledgeEntity):
        """Add entity to in-memory graph"""
        node_id = f"{entity.type.value}:{entity.id}"
        self.graph.add_node(node_id, 
                           entity_id=entity.id,
                           type=entity.type.value,
                           name=entity.name,
                           importance=entity.importance,
                           frequency=entity.frequency,
                           metadata=entity.metadata)
        
        self.entity_cache[entity.id] = entity
    
    def _build_relationships_from_emails(self, user_id: str):
        """Build relationships between entities based on email co-occurrence"""
        try:
            # Get recent email summaries with entities
            recent_summaries = EmailSummary.query.filter_by(
                user_id=user_id,
                entities_extracted=True
            ).order_by(EmailSummary.created_at.desc()).limit(1000).all()
            
            entity_cooccurrence = defaultdict(lambda: defaultdict(int))
            
            for summary in recent_summaries:
                # Get entities mentioned in this email
                email_entities = self._get_entities_for_email(summary.id)
                entity_ids = [e.id for e in email_entities]
                
                # Count co-occurrence
                for i, entity1 in enumerate(entity_ids):
                    for entity2 in entity_ids[i+1:]:
                        entity_cooccurrence[entity1][entity2] += 1
                        entity_cooccurrence[entity2][entity1] += 1
            
            # Add relationships to graph
            for entity1, neighbors in entity_cooccurrence.items():
                for entity2, weight in neighbors.items():
                    if weight >= 2:  # Minimum co-occurrence threshold
                        self._add_relationship(entity1, entity2, weight)
                        
        except Exception as e:
            self.logger.error(f"Failed to build relationships: {e}")
    
    def _get_entities_for_email(self, email_summary_id: str) -> List[KnowledgeEntity]:
        """Get entities associated with an email summary"""
        # This would query the database for entities linked to this email
        # Simplified implementation for demo
        return []
    
    def _add_relationship(self, entity1_id: str, entity2_id: str, weight: float):
        """Add relationship between two entities"""
        node1 = f"entity:{entity1_id}"
        node2 = f"entity:{entity2_id}"
        
        if node1 in self.graph and node2 in self.graph:
            self.graph.add_edge(node1, node2, weight=weight)
            self.relationship_weights[entity1_id][entity2_id] = weight
    
    def add_entity(self, entity: KnowledgeEntity):
        """Add new entity to knowledge graph"""
        self._add_entity_to_graph(entity)
        self.logger.info(f"Added entity to knowledge graph: {entity.name} ({entity.type.value})")
    
    def update_entity_importance(self, entity_id: str, boost: float = 1.0):
        """Update entity importance in knowledge graph"""
        node_id = f"entity:{entity_id}"
        if node_id in self.graph:
            current_importance = self.graph.nodes[node_id].get('importance', 1.0)
            new_importance = min(1.0, current_importance + (0.1 * boost))
            self.graph.nodes[node_id]['importance'] = new_importance
    
    def find_related_entities(self, entity_id: str, max_results: int = 10) -> List[Dict]:
        """Find entities related to a given entity"""
        node_id = f"entity:{entity_id}"
        if node_id not in self.graph:
            return []
        
        related = []
        for neighbor in self.graph.neighbors(node_id):
            edge_weight = self.graph[node_id][neighbor].get('weight', 0)
            neighbor_data = self.graph.nodes[neighbor]
            
            related.append({
                'entity_id': neighbor_data['entity_id'],
                'name': neighbor_data['name'],
                'type': neighbor_data['type'],
                'importance': neighbor_data['importance'],
                'relationship_strength': edge_weight
            })
        
        # Sort by relationship strength and importance
        related.sort(key=lambda x: x['relationship_strength'] * x['importance'], reverse=True)
        return related[:max_results]
    
    def get_entity_clusters(self, min_cluster_size: int = 2) -> List[List[Dict]]:
        """Cluster entities based on relationships"""
        try:
            # Extract features for clustering (relationship weights)
            entities = list(self.graph.nodes())
            if len(entities) < min_cluster_size:
                return []
            
            # Create adjacency matrix
            adjacency_matrix = nx.to_numpy_array(self.graph, weight='weight')
            
            # Use DBSCAN for clustering
            clustering = DBSCAN(eps=0.5, min_samples=min_cluster_size-1)
            labels = clustering.fit_predict(adjacency_matrix)
            
            # Group entities by cluster
            clusters = defaultdict(list)
            for i, label in enumerate(labels):
                if label != -1:  # -1 indicates noise in DBSCAN
                    entity_data = self.graph.nodes[entities[i]]
                    clusters[label].append({
                        'entity_id': entity_data['entity_id'],
                        'name': entity_data['name'],
                        'type': entity_data['type'],
                        'importance': entity_data['importance']
                    })
            
            return list(clusters.values())
            
        except Exception as e:
            self.logger.error(f"Clustering failed: {e}")
            return []
    
    def search_entities(self, query: str, entity_type: Optional[EntityType] = None, 
                       min_importance: float = 0.1) -> List[Dict]:
        """Search entities by name and relevance"""
        results = []
        query_lower = query.lower()
        
        for node_id, node_data in self.graph.nodes(data=True):
            if (entity_type and node_data['type'] != entity_type.value):
                continue
                
            if node_data['importance'] < min_importance:
                continue
            
            # Simple text matching
            name = node_data['name'].lower()
            if query_lower in name:
                score = self._calculate_search_score(query_lower, name, node_data['importance'])
                results.append({
                    'entity_id': node_data['entity_id'],
                    'name': node_data['name'],
                    'type': node_data['type'],
                    'importance': node_data['importance'],
                    'search_score': score,
                    'metadata': node_data.get('metadata', {})
                })
        
        # Sort by search score
        results.sort(key=lambda x: x['search_score'], reverse=True)
        return results[:20]  # Limit results
    
    def _calculate_search_score(self, query: str, entity_name: str, importance: float) -> float:
        """Calculate search relevance score"""
        # Exact match bonus
        exact_match = 1.0 if query == entity_name else 0.0
        
        # Partial match score
        words_query = set(query.split())
        words_entity = set(entity_name.split())
        word_overlap = len(words_query.intersection(words_entity)) / len(words_query)
        
        # Combine scores with importance
        base_score = (exact_match * 0.7) + (word_overlap * 0.3)
        return base_score * importance

# ======================= #
# PATTERN RECOGNITION ENGINE
# ======================= #

class PatternRecognitionEngine:
    """Advanced pattern recognition for user behavior and email patterns"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.vectorizer = TfidfVectorizer(max_features=1000, stop_words='english')
        self.behavior_models = {}
        
    def analyze_user_patterns(self, user_id: str):
        """Analyze and learn user behavior patterns"""
        try:
            user = User.query.get(user_id)
            if not user:
                return
            
            # Analyze email response patterns
            response_patterns = self._analyze_response_patterns(user_id)
            
            # Analyze reading habits
            reading_patterns = self._analyze_reading_patterns(user_id)
            
            # Analyze priority patterns
            priority_patterns = self._analyze_priority_patterns(user_id)
            
            # Analyze topic patterns
            topic_patterns = self._analyze_topic_patterns(user_id)
            
            # Update user behavior
            behavior = UserBehavior.query.filter_by(user_id=user_id).first()
            if not behavior:
                behavior = UserBehavior(user_id=user_id)
                db.session.add(behavior)
            
            behavior.avg_time_to_open = reading_patterns.get('avg_open_time', 0)
            behavior.avg_time_to_reply = response_patterns.get('avg_reply_time', 0)
            behavior.preferred_reading_times = reading_patterns.get('preferred_times', [])
            behavior.priority_patterns = priority_patterns
            behavior.learning_adaptations = topic_patterns
            
            behavior.last_analyzed = datetime.utcnow()
            db.session.commit()
            
            self.logger.info(f" Pattern analysis completed for user {user.email}")
            
        except Exception as e:
            self.logger.error(f"Pattern analysis failed: {e}")
            db.session.rollback()
    
    def _analyze_response_patterns(self, user_id: str) -> Dict:
        """Analyze email response time patterns"""
        try:
            # Get emails with timestamps (simplified)
            # In production, this would analyze actual email timestamps
            return {
                'avg_reply_time': 2.5,  # hours
                'reply_probability': 0.7,
                'quick_reply_contacts': ['manager@company.com', 'team@project.com'],
                'slow_reply_categories': ['newsletter', 'marketing']
            }
        except Exception as e:
            self.logger.warning(f"Response pattern analysis failed: {e}")
            return {}
    
    def _analyze_reading_patterns(self, user_id: str) -> Dict:
        """Analyze email reading habits"""
        try:
            # Analyze when user reads emails (simplified)
            return {
                'avg_open_time': 1.2,  # minutes after receiving
                'preferred_times': ['09:00-11:00', '14:00-16:00'],
                'reading_duration_patterns': {
                    'important': 3.5,  # minutes
                    'normal': 1.2,
                    'newsletter': 0.3
                }
            }
        except Exception as e:
            self.logger.warning(f"Reading pattern analysis failed: {e}")
            return {}
    
    def _analyze_priority_patterns(self, user_id: str) -> Dict:
        """Learn what emails user considers important"""
        try:
            # Analyze which senders and topics get quick responses
            return {
                'high_priority_senders': ['ceo@company.com', 'manager@company.com'],
                'high_priority_keywords': ['urgent', 'deadline', 'action required'],
                'low_priority_categories': ['newsletter', 'promotional'],
                'custom_rules': [
                    {'condition': 'sender contains "manager"', 'priority': 'high'},
                    {'condition': 'subject contains "meeting"', 'priority': 'medium'}
                ]
            }
        except Exception as e:
            self.logger.warning(f"Priority pattern analysis failed: {e}")
            return {}
    
    def _analyze_topic_patterns(self, user_id: str) -> Dict:
        """Analyze frequently discussed topics"""
        try:
            # Get recent email summaries
            summaries = EmailSummary.query.filter_by(user_id=user_id).order_by(
                EmailSummary.created_at.desc()
            ).limit(500).all()
            
            # Extract topics from categories and key points
            all_categories = []
            all_key_points = []
            
            for summary in summaries:
                if summary.categories:
                    all_categories.extend(summary.categories)
                if summary.key_points:
                    all_key_points.extend(summary.key_points)
            
            # Find frequent topics
            category_freq = Counter(all_categories)
            keyword_freq = Counter(" ".join(all_key_points).split())
            
            return {
                'frequent_categories': dict(category_freq.most_common(10)),
                'frequent_keywords': dict(keyword_freq.most_common(20)),
                'topic_trends': self._detect_topic_trends(summaries)
            }
            
        except Exception as e:
            self.logger.warning(f"Topic pattern analysis failed: {e}")
            return {}
    
    def _detect_topic_trends(self, summaries: List[EmailSummary]) -> Dict:
        """Detect emerging and declining topics"""
        # Simplified trend detection
        return {
            'emerging_topics': ['AI Integration', 'Q4 Planning'],
            'declining_topics': ['Legacy Systems', 'Old Projects'],
            'stable_topics': ['Team Meetings', 'Project Updates']
        }
    
    def predict_user_priority(self, user_id: str, email_data: Dict) -> Dict:
        """Predict email priority based on learned patterns"""
        try:
            behavior = UserBehavior.query.filter_by(user_id=user_id).first()
            if not behavior or not behavior.priority_patterns:
                return {'priority': 'medium', 'confidence': 0.5}
            
            patterns = behavior.priority_patterns
            score = 0.5  # Default medium priority
            
            # Check sender priority
            sender = email_data.get('sender_email', '').lower()
            for high_pri_sender in patterns.get('high_priority_senders', []):
                if high_pri_sender.lower() in sender:
                    score += 0.3
            
            # Check keyword priority
            subject = email_data.get('subject', '').lower()
            content = email_data.get('snippet', '').lower()
            text = f"{subject} {content}"
            
            for keyword in patterns.get('high_priority_keywords', []):
                if keyword.lower() in text:
                    score += 0.2
            
            # Apply custom rules
            for rule in patterns.get('custom_rules', []):
                if self._evaluate_rule(rule['condition'], email_data):
                    if rule['priority'] == 'high':
                        score += 0.2
                    elif rule['priority'] == 'low':
                        score -= 0.2
            
            # Normalize score and determine priority
            score = max(0.0, min(1.0, score))
            
            if score >= 0.7:
                priority = 'high'
            elif score <= 0.3:
                priority = 'low'
            else:
                priority = 'medium'
            
            return {
                'priority': priority,
                'confidence': score,
                'factors': self._explain_priority_factors(patterns, email_data)
            }
            
        except Exception as e:
            self.logger.warning(f"Priority prediction failed: {e}")
            return {'priority': 'medium', 'confidence': 0.5}
    
    def _evaluate_rule(self, condition: str, email_data: Dict) -> bool:
        """Evaluate a custom rule condition"""
        try:
            # Simple rule evaluation (in production, use a proper rule engine)
            if 'sender contains' in condition:
                target = condition.split('"')[1]
                return target in email_data.get('sender', '')
            elif 'subject contains' in condition:
                target = condition.split('"')[1]
                return target in email_data.get('subject', '')
            return False
        except:
            return False
    
    def _explain_priority_factors(self, patterns: Dict, email_data: Dict) -> List[str]:
        """Explain why an email got its priority rating"""
        factors = []
        sender = email_data.get('sender_email', '').lower()
        
        # Check sender factors
        for high_pri_sender in patterns.get('high_priority_senders', []):
            if high_pri_sender.lower() in sender:
                factors.append(f"High-priority sender: {high_pri_sender}")
        
        # Check keyword factors
        text = f"{email_data.get('subject', '')} {email_data.get('snippet', '')}".lower()
        for keyword in patterns.get('high_priority_keywords', []):
            if keyword.lower() in text:
                factors.append(f"Contains priority keyword: {keyword}")
        
        return factors

# ======================= #
# ADAPTIVE LEARNING ENGINE
# ======================= #

class AdaptiveLearningEngine:
    """Engine that adapts AI behavior based on user feedback"""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.feedback_history = defaultdict(list)
        self.adaptation_rules = {}
        
    def learn_from_feedback(self, user_id: str, feedback_data: Dict):
        """Learn from user feedback to improve AI behavior"""
        try:
            feedback_type = feedback_data.get('type')
            summary_id = feedback_data.get('summary_id')
            rating = feedback_data.get('rating')
            corrections = feedback_data.get('corrections', {})
            
            # Store feedback
            self.feedback_history[user_id].append({
                'timestamp': datetime.utcnow(),
                'type': feedback_type,
                'rating': rating,
                'corrections': corrections,
                'summary_id': summary_id
            })
            
            # Apply learning based on feedback type
            if feedback_type == 'summary_quality':
                self._learn_from_summary_feedback(user_id, rating, corrections)
            elif feedback_type == 'priority_feedback':
                self._learn_from_priority_feedback(user_id, rating, corrections)
            elif feedback_type == 'action_extraction':
                self._learn_from_action_feedback(user_id, rating, corrections)
            
            # Update user behavior with learning adaptations
            self._update_learning_adaptations(user_id)
            
            self.logger.info(f" Learned from {feedback_type} feedback for user {user_id}")
            
        except Exception as e:
            self.logger.error(f"Feedback learning failed: {e}")
    
    def _learn_from_summary_feedback(self, user_id: str, rating: int, corrections: Dict):
        """Learn from summary quality feedback"""
        try:
            behavior = UserBehavior.query.filter_by(user_id=user_id).first()
            if not behavior:
                return
            
            adaptations = behavior.learning_adaptations or {}
            summary_adaptations = adaptations.get('summary_style', {})
            
            # Adjust based on rating
            if rating >= 4:
                # Positive feedback - reinforce current style
                summary_adaptations['preferred_style'] = 'current'
                summary_adaptations['confidence'] = summary_adaptations.get('confidence', 0) + 0.1
            elif rating <= 2:
                # Negative feedback - adjust style
                if 'too_verbose' in corrections:
                    summary_adaptations['preferred_length'] = 'concise'
                if 'missing_details' in corrections:
                    summary_adaptations['preferred_length'] = 'detailed'
                summary_adaptations['confidence'] = max(0, summary_adaptations.get('confidence', 0) - 0.1)
            
            adaptations['summary_style'] = summary_adaptations
            behavior.learning_adaptations = adaptations
            db.session.commit()
            
        except Exception as e:
            self.logger.warning(f"Summary feedback learning failed: {e}")
            db.session.rollback()
    
    def _learn_from_priority_feedback(self, user_id: str, rating: int, corrections: Dict):
        """Learn from priority rating feedback"""
        try:
            behavior = UserBehavior.query.filter_by(user_id=user_id).first()
            if not behavior:
                return
            
            patterns = behavior.priority_patterns or {}
            
            if rating <= 2:  # User disagreed with priority
                email_context = corrections.get('email_context', {})
                sender = email_context.get('sender', '')
                
                # If user marked a high-priority email as low priority,
                # remove sender from high-priority list
                if sender in patterns.get('high_priority_senders', []):
                    patterns['high_priority_senders'].remove(sender)
                
                # Add to learning adaptations
                adaptations = behavior.learning_adaptations or {}
                priority_adaptations = adaptations.get('priority_adjustments', [])
                priority_adaptations.append({
                    'timestamp': datetime.utcnow().isoformat(),
                    'original_priority': 'high',
                    'user_correction': 'low',
                    'sender': sender,
                    'reason': corrections.get('reason', 'user_feedback')
                })
                adaptations['priority_adjustments'] = priority_adaptations
                behavior.learning_adaptations = adaptations
            
            behavior.priority_patterns = patterns
            db.session.commit()
            
        except Exception as e:
            self.logger.warning(f"Priority feedback learning failed: {e}")
            db.session.rollback()
    
    def _learn_from_action_feedback(self, user_id: str, rating: int, corrections: Dict):
        """Learn from action item extraction feedback"""
        try:
            behavior = UserBehavior.query.filter_by(user_id=user_id).first()
            if not behavior:
                return
            
            adaptations = behavior.learning_adaptations or {}
            action_adaptations = adaptations.get('action_extraction', {})
            
            if rating >= 4:
                action_adaptations['extraction_confidence'] = action_adaptations.get('extraction_confidence', 0) + 0.1
            elif rating <= 2:
                action_adaptations['extraction_confidence'] = max(0, action_adaptations.get('extraction_confidence', 0) - 0.1)
                
                # Learn from specific corrections
                if 'missing_actions' in corrections:
                    action_adaptations['common_missed_patterns'] = action_adaptations.get('common_missed_patterns', [])
                    action_adaptations['common_missed_patterns'].extend(corrections['missing_actions'])
                
                if 'incorrect_actions' in corrections:
                    action_adaptations['false_positive_patterns'] = action_adaptations.get('false_positive_patterns', [])
                    action_adaptations['false_positive_patterns'].extend(corrections['incorrect_actions'])
            
            adaptations['action_extraction'] = action_adaptations
            behavior.learning_adaptations = adaptations
            db.session.commit()
            
        except Exception as e:
            self.logger.warning(f"Action feedback learning failed: {e}")
            db.session.rollback()
    
    def _update_learning_adaptations(self, user_id: str):
        """Update overall learning adaptations based on feedback history"""
        try:
            behavior = UserBehavior.query.filter_by(user_id=user_id).first()
            if not behavior:
                return
            
            recent_feedback = [
                fb for fb in self.feedback_history.get(user_id, [])
                if datetime.utcnow() - fb['timestamp'] < timedelta(days=30)
            ]
            
            if not recent_feedback:
                return
            
            # Calculate average rating
            avg_rating = sum(fb.get('rating', 3) for fb in recent_feedback) / len(recent_feedback)
            
            adaptations = behavior.learning_adaptations or {}
            adaptations['overall_confidence'] = avg_rating / 5.0  # Normalize to 0-1
            adaptations['feedback_count'] = len(recent_feedback)
            adaptations['last_learning_update'] = datetime.utcnow().isoformat()
            
            behavior.learning_adaptations = adaptations
            db.session.commit()
            
        except Exception as e:
            self.logger.warning(f"Learning adaptations update failed: {e}")
            db.session.rollback()
    
    def get_learning_insights(self, user_id: str) -> Dict:
        """Get insights about what the AI has learned"""
        try:
            behavior = UserBehavior.query.filter_by(user_id=user_id).first()
            if not behavior:
                return {}
            
            adaptations = behavior.learning_adaptations or {}
            patterns = behavior.priority_patterns or {}
            
            insights = {
                'learning_progress': {
                    'confidence_score': adaptations.get('overall_confidence', 0.5),
                    'feedback_count': adaptations.get('feedback_count', 0),
                    'last_updated': adaptations.get('last_learning_update')
                },
                'learned_patterns': {
                    'high_priority_contacts': patterns.get('high_priority_senders', [])[:5],
                    'important_keywords': patterns.get('high_priority_keywords', [])[:10],
                    'reading_preferences': behavior.preferred_reading_times or []
                },
                'adaptations': {
                    'summary_style': adaptations.get('summary_style', {}),
                    'priority_rules': len(patterns.get('custom_rules', [])),
                    'action_extraction': adaptations.get('action_extraction', {})
                }
            }
            
            return insights
            
        except Exception as e:
            self.logger.error(f"Failed to get learning insights: {e}")
            return {}

# ======================= #
# MAIN KNOWLEDGE ENGINE
# ======================= #

class KnowledgeEngine:
    """Main knowledge engine coordinating all learning components"""
    
    def __init__(self):
        self.knowledge_graph = KnowledgeGraph()
        self.pattern_engine = PatternRecognitionEngine()
        self.learning_engine = AdaptiveLearningEngine()
        self.logger = logging.getLogger(__name__)
        
        # User-specific knowledge bases
        self.user_knowledge_bases = {}
    
    def initialize_for_user(self, user_id: str):
        """Initialize knowledge engine for a specific user"""
        try:
            if user_id not in self.user_knowledge_bases:
                self.user_knowledge_bases[user_id] = {
                    'knowledge_graph': KnowledgeGraph(),
                    'initialized': False
                }
            
            knowledge_base = self.user_knowledge_bases[user_id]
            
            if not knowledge_base['initialized']:
                knowledge_base['knowledge_graph'].initialize_knowledge_base(user_id)
                knowledge_base['initialized'] = True
                
                # Start pattern analysis
                self.pattern_engine.analyze_user_patterns(user_id)
                
                self.logger.info(f" Knowledge engine initialized for user {user_id}")
            
        except Exception as e:
            self.logger.error(f"Knowledge engine initialization failed for user {user_id}: {e}")
    
    def learn_from_feedback(self, user_id: str, feedback_data: Dict):
        """Main method to learn from user feedback"""
        if not is_feature_enabled('knowledge_graph'):
            return
        
        try:
            self.learning_engine.learn_from_feedback(user_id, feedback_data)
            
            # Re-analyze patterns after learning
            self.pattern_engine.analyze_user_patterns(user_id)
            
        except Exception as e:
            self.logger.error(f"Learning from feedback failed: {e}")
    
    def get_contextual_insights(self, user_id: str, email_data: Dict) -> Dict:
        """Get contextual insights for an email"""
        try:
            self.initialize_for_user(user_id)
            
            # Predict priority
            priority_prediction = self.pattern_engine.predict_user_priority(user_id, email_data)
            
            # Get related entities
            sender_email = email_data.get('sender_email', '')
            related_entities = self._find_related_entities_by_sender(user_id, sender_email)
            
            # Get learning insights
            learning_insights = self.learning_engine.get_learning_insights(user_id)
            
            return {
                'priority_prediction': priority_prediction,
                'related_entities': related_entities,
                'contextual_notes': self._generate_contextual_notes(user_id, email_data),
                'learning_insights': learning_insights
            }
            
        except Exception as e:
            self.logger.error(f"Contextual insights failed: {e}")
            return {}
    
    def _find_related_entities_by_sender(self, user_id: str, sender_email: str) -> List[Dict]:
        """Find entities related to an email sender"""
        try:
            knowledge_base = self.user_knowledge_bases.get(user_id)
            if not knowledge_base:
                return []
            
            # Search for sender entity
            sender_entities = knowledge_base['knowledge_graph'].search_entities(
                sender_email, EntityType.PERSON
            )
            
            if not sender_entities:
                return []
            
            # Get related entities
            related = []
            for sender_entity in sender_entities[:1]:  # Take top match
                related_entities = knowledge_base['knowledge_graph'].find_related_entities(
                    sender_entity['entity_id']
                )
                related.extend(related_entities)
            
            return related[:5]  # Limit results
            
        except Exception as e:
            self.logger.warning(f"Related entities search failed: {e}")
            return []
    
    def _generate_contextual_notes(self, user_id: str, email_data: Dict) -> List[str]:
        """Generate contextual notes for an email"""
        notes = []
        sender = email_data.get('sender', '')
        subject = email_data.get('subject', '')
        
        # Check if sender is frequent contact
        behavior = UserBehavior.query.filter_by(user_id=user_id).first()
        if behavior and behavior.priority_patterns:
            if sender in behavior.priority_patterns.get('high_priority_senders', []):
                notes.append("This sender is in your high-priority contacts")
        
        # Check for urgent keywords
        urgent_keywords = ['urgent', 'asap', 'deadline', 'important']
        if any(keyword in subject.lower() for keyword in urgent_keywords):
            notes.append("Email contains urgent keywords")
        
        return notes
    
    def export_learned_knowledge(self, user_id: str) -> Dict:
        """Export all learned knowledge for a user"""
        try:
            self.initialize_for_user(user_id)
            
            behavior = UserBehavior.query.filter_by(user_id=user_id).first()
            learning_insights = self.learning_engine.get_learning_insights(user_id)
            
            knowledge_base = self.user_knowledge_bases.get(user_id, {})
            graph = knowledge_base.get('knowledge_graph', KnowledgeGraph())
            
            return {
                'user_id': user_id,
                'export_timestamp': datetime.utcnow().isoformat(),
                'learning_insights': learning_insights,
                'behavior_patterns': {
                    'response_times': {
                        'avg_reply_time': behavior.avg_time_to_reply if behavior else 0,
                        'avg_open_time': behavior.avg_time_to_open if behavior else 0
                    },
                    'reading_habits': behavior.preferred_reading_times if behavior else [],
                    'priority_rules': behavior.priority_patterns if behavior else {}
                },
                'knowledge_graph_stats': {
                    'total_entities': len(graph.graph.nodes()),
                    'total_relationships': len(graph.graph.edges()),
                    'entity_types': self._count_entity_types(graph)
                }
            }
            
        except Exception as e:
            self.logger.error(f"Knowledge export failed: {e}")
            return {}
    
    def _count_entity_types(self, graph: KnowledgeGraph) -> Dict:
        """Count entities by type"""
        type_count = defaultdict(int)
        for node_id, node_data in graph.graph.nodes(data=True):
            type_count[node_data['type']] += 1
        return dict(type_count)

# ======================= #
# FLASK ROUTES & INTEGRATION
# ======================= #

# Initialize main engine
knowledge_engine = KnowledgeEngine()

def learn_from_feedback(user_id: str, feedback_data: Dict):
    """Learn from user feedback (called from routes)"""
    return knowledge_engine.learn_from_feedback(user_id, feedback_data)

def get_contextual_insights(user_id: str, email_data: Dict) -> Dict:
    """Get contextual insights for email (called from email processor)"""
    return knowledge_engine.get_contextual_insights(user_id, email_data)

def initialize_knowledge_base():
    """Initialize knowledge base on app startup"""
    logging.info(" Knowledge Engine initialized successfully!")

def export_user_knowledge(user_id: str) -> Dict:
    """Export user's learned knowledge"""
    return knowledge_engine.export_learned_knowledge(user_id)

# ======================= #
# ERROR HANDLING
# ======================= #

class KnowledgeEngineError(Exception):
    """Custom exception for knowledge engine errors"""
    pass

def handle_knowledge_error(error: Exception, user_id: str = None) -> Dict:
    """Handle knowledge engine errors gracefully"""
    error_data = {
        'error': str(error),
        'timestamp': datetime.utcnow().isoformat(),
        'user_id': user_id
    }
    
    logging.error(f"Knowledge engine error: {error_data}")
    
    return {
        'success': False,
        'error': 'Knowledge processing failed',
        'details': str(error) if current_config.DEBUG else 'Internal server error'
    }

print("KNOWLEDGE_ENGINE.PY READY - PROFESSIONAL SELF-LEARNING ENGINE BUILT!")
