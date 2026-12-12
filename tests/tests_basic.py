"""
Comprehensive Test Suite for Gmail AI Summarizer

Tests covering core functionality, self-learning features, and integration points.
Aligned with the architecture phases and learning capabilities.
"""

import pytest
import asyncio
from unittest.mock import Mock, patch, AsyncMock
from datetime import datetime, timedelta
import json
import os
import sys

# Add parent directory to path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from models import User, EmailSummary, KnowledgeEntity, LearningFeedback
from email_processor import EmailProcessor
from knowledge_engine import KnowledgeEngine
from personalization import PersonalizationEngine
from utils import SecurityUtils, EmailParser, AIClient, LearningTracker


class TestBase:
    """Base test class with common utilities"""
    
    @pytest.fixture
    def client(self):
        """Flask test client"""
        with app.test_client() as client:
            app.config['TESTING'] = True
            yield client
    
    @pytest.fixture
    def sample_user_data(self):
        """Sample user data for testing"""
        return {
            "email": "test@example.com",
            "name": "Test User",
            "gmail_address": "test@gmail.com",
            "preferences": {
                "summary_style": "bullet_points",
                "detail_level": "detailed",
                "learning_enabled": True
            }
        }
    
    @pytest.fixture
    def sample_email_data(self):
        """Sample email data for processing tests"""
        return {
            "id": "test_email_123",
            "subject": "Quarterly Planning Meeting",
            "sender": "manager@company.com",
            "recipients": ["test@example.com"],
            "body": """
            Hi team,
            
            We need to schedule our Q4 planning meeting. Please review the attached documents 
            and come prepared to discuss:
            - Budget allocations
            - Project timelines  
            - Resource requirements
            - Risk assessment
            
            The meeting will be next Tuesday at 2 PM.
            
            Best regards,
            Manager
            """,
            "timestamp": datetime.utcnow().isoformat(),
            "labels": ["INBOX", "IMPORTANT"]
        }
    
    @pytest.fixture
    def mock_ai_response(self):
        """Mock AI summarization response"""
        return {
            "summary": "Q4 planning meeting scheduled for Tuesday. Topics: budget, timelines, resources, risks.",
            "key_points": [
                "Schedule Q4 planning meeting",
                "Review attached documents", 
                "Discuss budget, timelines, resources, risks",
                "Meeting next Tuesday at 2 PM"
            ],
            "priority": "high",
            "category": "work_planning",
            "entities": {
                "people": ["Manager"],
                "projects": ["Q4 Planning"],
                "dates": ["next Tuesday at 2 PM"],
                "topics": ["budget", "timelines", "resources", "risks"]
            }
        }


class TestAuthentication(TestBase):
    """Test authentication and security features"""
    
    def test_oauth_flow_initiation(self, client):
        """Test OAuth flow initiation"""
        response = client.get('/auth/google')
        assert response.status_code in [302, 200]
        assert 'accounts.google.com' in response.location or 'google' in response.data.decode()
    
    def test_token_validation(self):
        """Test JWT token validation"""
        security = SecurityUtils()
        test_payload = {"user_id": "123", "email": "test@example.com"}
        
        token = security.generate_token(test_payload)
        decoded = security.validate_token(token)
        
        assert decoded["user_id"] == "123"
        assert decoded["email"] == "test@example.com"
    
    def test_data_encryption(self):
        """Test sensitive data encryption"""
        security = SecurityUtils()
        sensitive_data = "confidential_email_content"
        
        encrypted = security.encrypt_data(sensitive_data)
        decrypted = security.decrypt_data(encrypted)
        
        assert decrypted == sensitive_data
        assert encrypted != sensitive_data


class TestEmailProcessing(TestBase):
    """Test email processing and summarization"""
    
    @pytest.mark.asyncio
    async def test_email_parsing(self, sample_email_data):
        """Test email content parsing"""
        parser = EmailParser()
        
        parsed = parser.parse_email(sample_email_data)
        
        assert parsed["subject"] == "Quarterly Planning Meeting"
        assert "manager@company.com" in parsed["sender"]
        assert len(parsed["body_clean"]) > 0
        assert "Q4" in parsed["body_clean"]
    
    @pytest.mark.asyncio
    async def test_ai_summarization(self, sample_email_data, mock_ai_response):
        """Test AI summarization functionality"""
        with patch('email_processor.AIClient') as mock_ai:
            mock_instance = mock_ai.return_value
            mock_instance.summarize_email.return_value = mock_ai_response
            
            processor = EmailProcessor()
            result = await processor.process_email(sample_email_data)
            
            assert result["summary"] == mock_ai_response["summary"]
            assert len(result["key_points"]) > 0
            assert result["priority"] == "high"
            mock_instance.summarize_email.assert_called_once()
    
    @pytest.mark.asyncio
    async def test_entity_extraction(self, sample_email_data, mock_ai_response):
        """Test entity extraction from emails"""
        with patch('email_processor.AIClient') as mock_ai:
            mock_instance = mock_ai.return_value
            mock_instance.extract_entities.return_value = mock_ai_response["entities"]
            
            processor = EmailProcessor()
            entities = await processor.extract_entities(sample_email_data)
            
            assert "people" in entities
            assert "projects" in entities
            assert "Q4 Planning" in entities["projects"]
            assert "budget" in entities["topics"]


class TestKnowledgeEngine(TestBase):
    """Test self-learning knowledge engine"""
    
    @pytest.fixture
    def knowledge_engine(self):
        """Knowledge engine instance for testing"""
        return KnowledgeEngine(user_id="test_user_123")
    
    def test_entity_storage(self, knowledge_engine):
        """Test knowledge entity storage and retrieval"""
        entity_data = {
            "type": "project",
            "name": "Q4 Planning", 
            "attributes": {
                "status": "active",
                "priority": "high",
                "last_activity": datetime.utcnow()
            },
            "confidence": 0.95
        }
        
        # Store entity
        entity_id = knowledge_engine.store_entity(entity_data)
        assert entity_id is not None
        
        # Retrieve entity
        retrieved = knowledge_engine.get_entity("project", "Q4 Planning")
        assert retrieved["name"] == "Q4 Planning"
        assert retrieved["attributes"]["priority"] == "high"
    
    @pytest.mark.asyncio
    async def test_relationship_learning(self, knowledge_engine):
        """Test learning relationships between entities"""
        # Add multiple entities
        knowledge_engine.store_entity({
            "type": "person", 
            "name": "Manager",
            "attributes": {"role": "manager"}
        })
        
        knowledge_engine.store_entity({
            "type": "project",
            "name": "Q4 Planning", 
            "attributes": {"status": "active"}
        })
        
        # Learn relationship
        knowledge_engine.learn_relationship(
            source_type="person",
            source_name="Manager", 
            target_type="project",
            target_name="Q4 Planning",
            relationship="leads",
            confidence=0.9
        )
        
        relationships = knowledge_engine.get_relationships("Manager")
        assert any(r["target_name"] == "Q4 Planning" for r in relationships)
    
    def test_knowledge_graph_updates(self, knowledge_engine, mock_ai_response):
        """Test knowledge graph updates from email processing"""
        # Simulate email processing results
        email_result = {
            "entities": mock_ai_response["entities"],
            "summary": mock_ai_response["summary"],
            "category": "work_planning"
        }
        
        # Update knowledge graph
        updates = knowledge_engine.update_from_email(email_result)
        
        assert updates["entities_added"] > 0
        assert updates["relationships_updated"] >= 0
        assert "Q4 Planning" in str(updates["changes"])


class TestLearningSystem(TestBase):
    """Test self-learning and personalization features"""
    
    @pytest.fixture
    def personalization_engine(self):
        """Personalization engine for testing"""
        return PersonalizationEngine(user_id="test_user_123")
    
    @pytest.fixture
    def learning_tracker(self):
        """Learning tracker for testing"""
        return LearningTracker(user_id="test_user_123")
    
    def test_feedback_processing(self, learning_tracker):
        """Test processing user feedback for learning"""
        feedback_data = {
            "summary_id": "summary_123",
            "action": "edited",  # User edited the summary
            "original_summary": "Original AI summary",
            "user_edited_summary": "User improved summary", 
            "timestamp": datetime.utcnow(),
            "confidence_change": -0.2  # AI was less confident
        }
        
        result = learning_tracker.process_feedback(feedback_data)
        
        assert result["learning_applied"] == True
        assert result["model_updated"] == True
        assert "adjustments" in result
    
    @pytest.mark.asyncio
    async def test_behavior_tracking(self, personalization_engine):
        """Test user behavior tracking and pattern learning"""
        # Simulate user interactions
        interactions = [
            {"action": "read", "summary_id": "s1", "duration": 30, "category": "work"},
            {"action": "skip", "summary_id": "s2", "duration": 2, "category": "newsletter"},
            {"action": "save", "summary_id": "s3", "duration": 45, "category": "work"},
            {"action": "read", "summary_id": "s4", "duration": 25, "category": "personal"}
        ]
        
        for interaction in interactions:
            await personalization_engine.track_interaction(interaction)
        
        # Check learned preferences
        preferences = personalization_engine.get_learned_preferences()
        
        assert preferences["preferred_categories"] == ["work"]
        assert preferences["reading_habits"]["avg_read_time"] > 0
        assert "work" in preferences["engagement_scores"]
    
    def test_adaptive_summarization(self, personalization_engine, mock_ai_response):
        """Test adaptive summarization based on learned preferences"""
        # Set up learned preferences
        personalization_engine.update_preferences({
            "preferred_length": "brief",
            "key_topics": ["budget", "timelines"],
            "avoided_topics": ["risks"]  # User doesn't care about risks
        })
        
        # Test adaptation
        adapted_summary = personalization_engine.adapt_summary(
            mock_ai_response["summary"],
            mock_ai_response["key_points"],
            mock_ai_response["entities"]
        )
        
        assert len(adapted_summary) < len(mock_ai_response["summary"])
        assert "budget" in adapted_summary
        assert "risks" not in adapted_summary


class TestIntegration(TestBase):
    """Test integration between components"""
    
    @pytest.mark.asyncio
    async def test_end_to_end_processing(self, sample_email_data, mock_ai_response):
        """Test complete email processing pipeline"""
        with patch('email_processor.AIClient') as mock_ai, \
             patch('knowledge_engine.KnowledgeEngine') as mock_knowledge:
            
            # Mock AI response
            mock_ai_instance = mock_ai.return_value
            mock_ai_instance.summarize_email.return_value = mock_ai_response
            mock_ai_instance.extract_entities.return_value = mock_ai_response["entities"]
            
            # Mock knowledge engine
            mock_knowledge_instance = mock_knowledge.return_value
            mock_knowledge_instance.update_from_email.return_value = {
                "entities_added": 3,
                "relationships_updated": 2
            }
            
            # Process email
            processor = EmailProcessor()
            result = await processor.process_email(sample_email_data)
            
            # Verify results
            assert result["summary"] == mock_ai_response["summary"]
            assert result["processed"] == True
            assert result["knowledge_updated"] == True
            
            # Verify knowledge engine was called
            mock_knowledge_instance.update_from_email.assert_called_once()
    
    def test_user_journey_simulation(self, client, sample_user_data):
        """Simulate complete user journey"""
        # 1. User registration
        reg_response = client.post('/auth/register', json=sample_user_data)
        assert reg_response.status_code == 200
        
        # 2. Email processing request
        process_response = client.post('/api/process-emails', json={
            "user_id": "test_123",
            "email_count": 10
        })
        assert process_response.status_code in [200, 202]
        
        # 3. Get summaries
        summaries_response = client.get('/api/summaries?user_id=test_123')
        assert summaries_response.status_code == 200
        
        # 4. Provide feedback
        feedback_response = client.post('/api/feedback', json={
            "summary_id": "test_summary",
            "action": "rated",
            "rating": 4,
            "comments": "Good summary but missed key point"
        })
        assert feedback_response.status_code == 200


class TestPerformance(TestBase):
    """Test performance and scalability"""
    
    @pytest.mark.asyncio
    async def test_batch_processing(self):
        """Test batch email processing performance"""
        processor = EmailProcessor()
        
        # Create multiple sample emails
        sample_emails = [
            {
                "id": f"email_{i}",
                "subject": f"Test Email {i}",
                "body": f"This is test email content for email {i}",
                "sender": f"sender{i}@test.com"
            }
            for i in range(10)  # Test with 10 emails
        ]
        
        start_time = datetime.utcnow()
        results = await processor.process_batch(sample_emails)
        end_time = datetime.utcnow()
        
        processing_time = (end_time - start_time).total_seconds()
        
        assert len(results) == 10
        assert processing_time < 30  # Should process within 30 seconds
        assert all("summary" in result for result in results)
    
    def test_memory_usage(self):
        """Test memory usage during knowledge graph operations"""
        import psutil
        import os
        
        process = psutil.Process(os.getpid())
        initial_memory = process.memory_info().rss / 1024 / 1024  # MB
        
        # Perform memory-intensive operation
        engine = KnowledgeEngine(user_id="perf_test")
        for i in range(1000):
            engine.store_entity({
                "type": "test_entity",
                "name": f"Entity_{i}",
                "attributes": {"index": i}
            })
        
        final_memory = process.memory_info().rss / 1024 / 1024  # MB
        memory_increase = final_memory - initial_memory
        
        # Should use less than 50MB for 1000 entities
        assert memory_increase < 50, f"Memory usage too high: {memory_increase}MB"


class TestErrorHandling(TestBase):
    """Test error handling and edge cases"""
    
    @pytest.mark.asyncio
    async def test_ai_service_failure(self, sample_email_data):
        """Test graceful handling of AI service failures"""
        with patch('email_processor.AIClient') as mock_ai:
            mock_ai_instance = mock_ai.return_value
            mock_ai_instance.summarize_email.side_effect = Exception("AI Service Unavailable")
            
            processor = EmailProcessor()
            
            # Should not raise exception but return error result
            result = await processor.process_email(sample_email_data)
            
            assert result["error"] == True
            assert "AI Service Unavailable" in result["error_message"]
            assert result["processed"] == False
    
    def test_malformed_email_handling(self):
        """Test handling of malformed email data"""
        parser = EmailParser()
        
        malformed_emails = [
            {},  # Empty email
            {"subject": "No body"},  # Missing body
            {"body": "No subject"},  # Missing subject
            None,  # Null email
            {"subject": 123, "body": 456}  # Wrong data types
        ]
        
        for email in malformed_emails:
            result = parser.parse_email(email)
            assert "error" in result or "invalid" in str(result).lower()
    
    def test_database_connection_failure(self):
        """Test handling of database connection issues"""
        with patch('models.User.get') as mock_db:
            mock_db.side_effect = Exception("Database connection failed")
            
            # Should handle database errors gracefully
            try:
                User.get("test_user")
                assert False, "Should have raised exception"
            except Exception as e:
                assert "Database connection failed" in str(e)


if __name__ == "__main__":
    # Run tests directly
    pytest.main([__file__, "-v", "--cov=.", "--cov-report=html"])
