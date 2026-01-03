"""Test suite for Drive Organizer."""
import unittest
from unittest.mock import Mock, patch, MagicMock
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.utils import TokenBucket, is_target_mime_type, chunk_text
from src.config import Config


class TestTokenBucket(unittest.TestCase):
    """Test token bucket rate limiting."""
    
    def test_token_consumption(self):
        """Test basic token consumption."""
        bucket = TokenBucket(capacity=10, refill_rate=0)
        
        # Should consume successfully
        self.assertTrue(bucket.consume(5))
        self.assertEqual(bucket.tokens, 5)
        
        # Should fail when not enough tokens
        self.assertFalse(bucket.consume(10))
    
    def test_capacity_limit(self):
        """Test capacity is enforced."""
        bucket = TokenBucket(capacity=5, refill_rate=0)
        self.assertEqual(bucket.tokens, 5)
        
        bucket.tokens = 10  # Try to exceed
        bucket._refill()
        self.assertEqual(bucket.tokens, 5)  # Should be capped


class TestMimeTypeFilter(unittest.TestCase):
    """Test MIME type filtering."""
    
    def test_target_mime_types(self):
        """Test MIME type detection."""
        self.assertTrue(is_target_mime_type("application/pdf"))
        self.assertTrue(is_target_mime_type("text/plain"))
        self.assertFalse(is_target_mime_type("video/mp4"))
        self.assertFalse(is_target_mime_type("application/vnd.google-apps.folder"))


class TestTextChunking(unittest.TestCase):
    """Test text chunking utility."""
    
    def test_short_text(self):
        """Test short text is not chunked."""
        text = "Hello world"
        result = chunk_text(text, 1000)
        self.assertEqual(result, "Hello world")
    
    def test_long_text(self):
        """Test long text is chunked."""
        text = "A" * 2000
        result = chunk_text(text, 1000)
        self.assertEqual(len(result), 1012)  # 1000 + "...[truncated]"
        self.assertTrue(result.endswith("...[truncated]"))


class TestConfiguration(unittest.TestCase):
    """Test configuration management."""
    
    def test_config_defaults(self):
        """Test default configuration values."""
        config = Config()
        self.assertEqual(config.GEMINI_MODEL, "gemini-1.5-pro")
        self.assertEqual(config.ROOT_FOLDER_ID, "root")
        self.assertGreater(len(config.TARGET_MIME_TYPES), 0)


class TestStrategyGenerator(unittest.TestCase):
    """Test strategy generation."""
    
    @patch('src.strategy_generator.get_gemini')
    def test_blueprint_parsing(self, mock_gemini):
        """Test blueprint JSON parsing."""
        from src.strategy_generator import StrategyGenerator
        
        generator = StrategyGenerator()
        
        # Mock Gemini response
        response_text = '''{
            "global_taxonomy": ["/Finance", "/Documents"],
            "naming_convention": "YYYY-MM-DD_Type",
            "recommendations": ["Test recommendation"],
            "empty_folders": [],
            "consolidation_candidates": []
        }'''
        
        result = generator._parse_blueprint(response_text)
        
        self.assertIn("global_taxonomy", result)
        self.assertEqual(len(result["global_taxonomy"]), 2)


class TestExecutionController(unittest.TestCase):
    """Test execution controller."""
    
    @patch('src.execution.get_drive_service')
    def test_database_initialization(self, mock_service):
        """Test database is initialized."""
        from src.execution import ExecutionController
        
        with patch('os.path.exists', return_value=False):
            controller = ExecutionController()
            # Database should be created
            self.assertIsNotNone(controller.db_file)


if __name__ == "__main__":
    unittest.main()
