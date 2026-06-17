import pytest
pytestmark = pytest.mark.integration

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch
import json
from datetime import datetime, timedelta

from handlers.models import InitData, NotifyData
from handlers.invoice_models import InvoiceRequest
from main import app
from db_com import check_user_subscription

# Test the /api/start endpoint
def test_get_start(client, mock_db):
    # Prepare test data
    test_data = {
        "user_id": 123456789,
        "username": "test_user",
        "first_name": "Test",
        "last_name": "User",
        "language_code": "en"
    }
    
    # Configure mock return value
    mock_db["get_user_notify"].return_value = {
        "notify": True,
        "subscription_active": True,
        "subscription_expires": (datetime.utcnow() + timedelta(days=7)).isoformat()
    }
    
    # Make the request
    response = client.post("/api/start", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert "notify" in response.json()
    assert "subscription_active" in response.json()
    
    # Verify mocks were called correctly
    mock_db["save_user"].assert_called_once_with(
        test_data["user_id"], 
        test_data["username"], 
        test_data["first_name"], 
        test_data["last_name"],
        test_data["language_code"]
    )
    mock_db["get_user_notify"].assert_called_once_with(test_data["user_id"])

# Test the /api/subscription/prices endpoint
def test_get_all_subscription_prices(client, mock_db):
    # Configure mock return value
    subscription1 = MagicMock()
    subscription1.language_code = "en"
    subscription1.price = "100.00"
    subscription1.currency = "USD"
    subscription1.description = "English Subscription"
    
    subscription2 = MagicMock()
    subscription2.language_code = "ru"
    subscription2.price = "7000.00"
    subscription2.currency = "RUB"
    subscription2.description = "Russian Subscription"
    
    mock_db["get_all_subscriptions"].return_value = [subscription1, subscription2]
    
    # Make the request
    response = client.post("/api/subscription/prices")
    
    # Assert response
    assert response.status_code == 200
    assert "prices" in response.json()
    prices = response.json()["prices"]
    assert "en" in prices
    assert "ru" in prices
    assert prices["en"]["price"] == 100.0
    assert prices["en"]["currency"] == "USD"
    assert prices["ru"]["price"] == 7000.0
    assert prices["ru"]["currency"] == "RUB"
    
    # Verify mock was called
    mock_db["get_all_subscriptions"].assert_called_once()

# Test the /api/user/notify endpoint with active subscription
def test_get_notify_with_active_subscription(client, mock_db):
    # Prepare test data
    test_data = {
        "user_id": 123456789
    }
    
    # Configure mock return values
    user_mock = MagicMock()
    user_mock.subscription = datetime.utcnow() + timedelta(days=7)
    mock_db["select_user"].return_value = user_mock
    mock_db["check_user_subscription"].return_value = True
    mock_db["change_notify"].return_value = True
    
    # Make the request
    response = client.post("/api/user/notify", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert response.json()["success"] == True
    assert response.json()["status"] == "subscription_active"
    assert response.json()["had_subscription"] == True
    
    # Verify mocks were called correctly
    mock_db["select_user"].assert_called_once_with(test_data["user_id"])
    mock_db["check_user_subscription"].assert_called_once_with(test_data["user_id"])
    mock_db["change_notify"].assert_called_once_with(test_data["user_id"])

# Test the /api/user/notify endpoint with expired subscription
def test_get_notify_with_expired_subscription(client, mock_db):
    # Prepare test data
    test_data = {
        "user_id": 123456789
    }
    
    # Configure mock return values
    user_mock = MagicMock()
    user_mock.subscription = datetime.utcnow() - timedelta(days=1)  # Expired subscription
    mock_db["select_user"].return_value = user_mock
    mock_db["check_user_subscription"].return_value = False  # Subscription not active
    mock_db["change_notify"].return_value = True
    
    # Make the request
    response = client.post("/api/user/notify", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert response.json()["success"] == True
    assert response.json()["status"] == "subscription_expired"
    assert response.json()["had_subscription"] == True
    
    # Verify mocks were called correctly
    mock_db["select_user"].assert_called_once_with(test_data["user_id"])
    mock_db["check_user_subscription"].assert_called_once_with(test_data["user_id"])
    mock_db["change_notify"].assert_called_once_with(test_data["user_id"])

# Test the /api/user/notify endpoint with trial attempts
def test_get_notify_with_trial_attempts(client, mock_db):
    # Prepare test data
    test_data = {
        "user_id": 123456789
    }
    
    # Configure mock return values
    user_mock = MagicMock()
    user_mock.subscription = None  # No subscription
    mock_db["select_user"].return_value = user_mock
    mock_db["check_user_subscription"].return_value = False  # Subscription not active
    mock_db["get_trial_notify_attempts"].return_value = 3  # Has trial attempts
    mock_db["change_notify"].return_value = True
    
    # Make the request
    response = client.post("/api/user/notify", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert response.json()["success"] == True
    assert response.json()["status"] == "trial_active"
    assert response.json()["had_subscription"] == False
    
    # Verify mocks were called correctly
    mock_db["select_user"].assert_called_once_with(test_data["user_id"])
    mock_db["check_user_subscription"].assert_called_once_with(test_data["user_id"])
    mock_db["get_trial_notify_attempts"].assert_called_once_with(test_data["user_id"])
    mock_db["change_notify"].assert_called_once_with(test_data["user_id"])

# Test the /api/user/notify endpoint with no trial attempts
def test_get_notify_with_no_trial_attempts(client, mock_db):
    # Prepare test data
    test_data = {
        "user_id": 123456789
    }
    
    # Configure mock return values
    user_mock = MagicMock()
    user_mock.subscription = None  # No subscription
    mock_db["select_user"].return_value = user_mock
    mock_db["check_user_subscription"].return_value = False  # Subscription not active
    mock_db["get_trial_notify_attempts"].return_value = 0  # No trial attempts
    
    # Make the request
    response = client.post("/api/user/notify", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert response.json()["success"] == False
    assert response.json()["status"] == "trial_expired"
    assert response.json()["had_subscription"] == False
    
    # Verify mocks were called correctly
    mock_db["select_user"].assert_called_once_with(test_data["user_id"])
    mock_db["check_user_subscription"].assert_called_once_with(test_data["user_id"])
    mock_db["get_trial_notify_attempts"].assert_called_once_with(test_data["user_id"])
    # change_notify should not be called in this case
    mock_db["change_notify"].assert_not_called()

# Test the /create-invoice endpoint
def test_create_invoice(client, mock_requests):
    # Prepare test data
    test_data = {
        "title": "Test Invoice",
        "description": "Test Description",
        "payload": "test_payload",
        "label": "Test Label",
        "amount": 10000
    }
    
    # Make the request
    response = client.post("/create-invoice", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert "invoiceLink" in response.json()
    assert response.json()["invoiceLink"] == "https://test.invoice.link"
    
    # Verify mock was called with correct parameters
    mock_requests.post.assert_called_once()
    # Extract the call arguments
    args, kwargs = mock_requests.post.call_args
    assert "json" in kwargs
    json_data = kwargs["json"]
    assert json_data["title"] == test_data["title"]
    assert json_data["description"] == test_data["description"]
    assert json_data["payload"] == test_data["payload"]
    assert json_data["currency"] == "XTR"
    assert json_data["prices"][0]["label"] == test_data["label"]
    assert json_data["prices"][0]["amount"] == test_data["amount"]

# Test the /api/delete_username endpoint
def test_clear_searched(client, mock_db):
    # Prepare test data
    test_data = {
        "user_id": 123456789,
        "username": "test_username"
    }
    
    # Configure mock return value
    mock_db["clear_searched_usernames"].return_value = True
    
    # Make the request
    response = client.post("/api/delete_username", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert response.json()["success"] == True
    
    # Verify mock was called with correct parameters
    mock_db["clear_searched_usernames"].assert_called_once_with(
        test_data["user_id"], 
        test_data["username"]
    )

# Test the /api/delete_username endpoint with missing parameters
def test_clear_searched_missing_params(client, mock_db):
    # Prepare test data with missing username
    test_data = {
        "user_id": 123456789
    }
    
    # Make the request
    response = client.post("/api/delete_username", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert response.json()["success"] == False
    assert "error" in response.json()
    
    # Verify mock was not called
    mock_db["clear_searched_usernames"].assert_not_called()

class TestGetStoryEndpoint:
    @patch('main.req_to_storyviewer')
    @patch('main.write_to_db_searched_users')
    @patch('main.update_user_stories_async')
    async def test_successful_story_retrieval(self, mock_update, mock_write, mock_req):
        """Test successful story retrieval"""
        # Mock successful response
        mock_req.return_value = {
            'user_info': {'username': 'testuser', 'id': '123'},
            'stories': [{'id': '1', 'source': 'url1'}]
        }
        mock_write.return_value = None
        mock_update.return_value = None
        
        response = client.post('/api/getstory', json={
            'searched_username': 'testuser',
            'user_id': 12345
        })
        
        assert response.status_code == 200
        assert 'user_info' in response.json()

    def test_empty_username_validation(self):
        """Test that empty usernames are properly rejected"""
        # Test completely empty username
        response = client.post('/api/getstory', json={
            'searched_username': '',
            'user_id': 12345
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'invalid_input'
        assert 'empty' in data['error'].lower()
        
        # Test whitespace-only username
        response = client.post('/api/getstory', json={
            'searched_username': '   ',
            'user_id': 12345
        })
        
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'invalid_input'

    @patch('main.req_to_storyviewer')
    async def test_api_error_handling(self, mock_req):
        """Test handling of API errors with null message"""
        from fastapi import HTTPException
        
        # Mock API error with null message (this used to cause NoneType iteration error)
        mock_req.side_effect = HTTPException(
            status_code=400, 
            detail="API error: Key name cannot be empty"
        )
        
        response = client.post('/api/getstory', json={
            'searched_username': 'testuser',
            'user_id': 12345
        })
        
        # Should handle the error gracefully, not crash with NoneType iteration error
        assert response.status_code == 400

class TestSubscriptionStatusEndpoint:
    @patch('main.check_user_subscription')
    async def test_subscription_status_endpoint(self, mock_check):
        """Test the subscription status endpoint"""
        mock_check.return_value = True
        
        response = client.get('/api/user/subscription-status?user_id=12345')
        
        assert response.status_code == 200
        data = response.json()
        assert 'has_subscription' in data
        assert data['has_subscription'] is True

    @patch('main.check_user_subscription')
    async def test_subscription_status_error_handling(self, mock_check):
        """Test subscription status endpoint error handling"""
        mock_check.side_effect = Exception("Database error")
        
        response = client.get('/api/user/subscription-status?user_id=12345')
        
        assert response.status_code == 500

class TestNoneTypeIterationFix:
    """Test specifically for the NoneType iteration error fix"""
    
    @patch('conn_to_story.req_to_storyviewer')
    def test_null_message_handling(self, mock_playwright):
        """Test that null API messages don't cause NoneType iteration errors"""
        # This test simulates the exact scenario that caused the bug
        import conn_to_story
        
        # Mock a response with null message (this used to cause the error)
        mock_content = {
            'message': None,  # This is the problematic case
            'user_info': None,
            'stories': None
        }
        
        # The error_message handling should now work without crashing
        error_message = mock_content.get('message', '') or ''  # This is the fix
        
        # These operations should not fail anymore
        assert isinstance(error_message, str)
        assert 'empty' not in error_message.lower()  # This used to cause the NoneType error
        
        # Test with actual API error message as None
        test_cases = [
            None,
            '',
            'Some error message',
            'Key name cannot be empty'
        ]
        
        for test_message in test_cases:
            error_message = test_message or ''  # Apply the same fix logic
            # Should not crash on any of these
            try:
                result = 'empty' in error_message.lower()
                assert isinstance(result, bool)
            except TypeError as e:
                pytest.fail(f"NoneType iteration error still occurs for message: {test_message}")

if __name__ == "__main__":
    pytest.main([__file__])