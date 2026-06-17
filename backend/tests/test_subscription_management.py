import pytest
pytestmark = pytest.mark.integration

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch
import json
from datetime import datetime, timedelta

# Test the /api/getstory endpoint with direct async call
def test_get_story_direct_call(client, mock_db):
    # Prepare test data
    test_data = {
        "user_id": 123456789,
        "searched_username": "test_user"
    }
    
    # Mock the direct async function call
    with patch("main.req_to_storyviewer", new_callable=AsyncMock) as mock_req_to_storyviewer, \
         patch("main.write_to_db_searched_users", new_callable=AsyncMock) as mock_write_db, \
         patch("main.update_user_stories_async", new_callable=AsyncMock) as mock_update_stories:
        
        # Configure mock return value
        mock_req_to_storyviewer.return_value = {
        "user_info": {
            "username": "test_user",
            "full_name": "Test User",
            "profile_pic_url": "https://example.com/pic.jpg"
        },
        "stories": [
            {"id": "123", "url": "https://example.com/story1.jpg"}
        ]
    }
    
    # Make the request
    response = client.post("/api/getstory", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert "user_info" in response.json()
    assert response.json()["user_info"]["username"] == "test_user"
    assert "stories" in response.json()
    
    # Verify direct function calls
    mock_req_to_storyviewer.assert_called_once_with(test_data["searched_username"])
    mock_write_db.assert_called_once_with(test_data["searched_username"], test_data["user_id"])
    mock_update_stories.assert_called_once()

# Test the /api/getstory endpoint with error handling
def test_get_story_with_error(client, mock_db):
    # Prepare test data
    test_data = {
        "user_id": 123456789,
        "searched_username": "test_user"
    }
    
    # Mock the direct async function call to raise an exception
    with patch("main.req_to_storyviewer", new_callable=AsyncMock) as mock_req_to_storyviewer:
        mock_req_to_storyviewer.side_effect = Exception("Connection error")
    
    # Make the request
    response = client.post("/api/getstory", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert "error" in response.json()
    assert response.json()["status"] == "error"

    # Verify function was called
    mock_req_to_storyviewer.assert_called_with(test_data["searched_username"])

# Test the /api/getstory endpoint with no data found
def test_get_story_with_no_data(client, mock_db):
    # Prepare test data
    test_data = {
        "user_id": 123456789,
        "searched_username": "nonexistent_user"
    }
    
    # Mock the direct async function call to return no user_info
    with patch("main.req_to_storyviewer", new_callable=AsyncMock) as mock_req_to_storyviewer:
        mock_req_to_storyviewer.return_value = {
            "user_info": None,
            "stories": None
        }
    
    # Make the request
    response = client.post("/api/getstory", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert "error" in response.json()
    assert "status" in response.json()
    assert response.json()["status"] == "not_found"

    # Verify function was called 3 times (max_retries)
    assert mock_req_to_storyviewer.call_count == 3

# DEPRECATED: Tests for old Celery-based logic and removed /api/task endpoint
# These tests are disabled after moving to direct async calls

# def test_get_story_with_task_timeout(client, mock_db, mock_celery):
#     # OLD TEST - /api/getstory now uses direct async calls, no timeout scenario
#     pass

# def test_get_task_status_completed(client, mock_celery):
#     # OLD TEST - /api/task/{task_id} endpoint removed
#     pass

# def test_get_task_status_processing(client, mock_celery):
#     # OLD TEST - /api/task/{task_id} endpoint removed
#     pass

# def test_get_task_status_completed_no_data(client, mock_celery):
#     # OLD TEST - /api/task/{task_id} endpoint removed
#     pass

# Test the /api/admin/expiring_subscriptions endpoint
def test_get_expiring_subscriptions(client):
    # Mock the get_users_with_expiring_subscription function
    with patch("main.get_users_with_expiring_subscription", new_callable=AsyncMock) as mock_get_users:
        # Configure mock return value
        user1 = MagicMock()
        user1.telegram_id = 123456789
        user1.username = "user1"
        user1.first_name = "User"
        user1.last_name = "One"
        user1.subscription = datetime.utcnow() + timedelta(days=1)
        
        user2 = MagicMock()
        user2.telegram_id = 987654321
        user2.username = "user2"
        user2.first_name = "User"
        user2.last_name = "Two"
        user2.subscription = datetime.utcnow() + timedelta(days=1)
        
        mock_get_users.return_value = [user1, user2]
        
        # Make the request
        response = client.get("/api/admin/expiring_subscriptions?days=1")
        
        # Assert response
        assert response.status_code == 200
        assert "success" in response.json()
        assert "users_count" in response.json()
        assert "users" in response.json()
        assert response.json()["success"] == True
        assert response.json()["users_count"] == 2
        assert len(response.json()["users"]) == 2
        assert response.json()["users"][0]["telegram_id"] == 123456789
        assert response.json()["users"][1]["telegram_id"] == 987654321
        
        # Verify mock was called with correct parameter
        mock_get_users.assert_called_once_with(days_before_expiry=1)

# Test the /api/admin/test_subscription_reminders endpoint
def test_test_subscription_reminders(client, mock_celery):
    # Make the request
    response = client.post("/api/admin/test_subscription_reminders")
    
    # Assert response
    assert response.status_code == 200
    assert "success" in response.json()
    assert "message" in response.json()
    assert "task_id" in response.json()
    assert response.json()["success"] == True
    
    # Verify mock was called correctly
    mock_celery.send_task.assert_called_once_with('tasks.send_subscription_reminders')

# Test the /api/user/subscription-status endpoint
def test_get_user_subscription_status_active(client, mock_db):
    # Prepare test data
    test_data = {"user_id": 123456789}
    
    # Mock user with active subscription
    mock_user = MagicMock()
    mock_user.subscription = datetime.utcnow() + timedelta(days=5)
    
    mock_db["select_user"].return_value = mock_user
    mock_db["check_user_subscription"].return_value = True
    mock_db["get_trial_notify_attempts"].return_value = 0
    
    # Make the request
    response = client.post("/api/user/subscription-status", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    data = response.json()
    assert data["success"] == True
    assert data["status"] == "subscription_active"
    assert data["has_subscription"] == True
    assert data["subscription_expires"] is not None
    assert data["trial_attempts"] is None

def test_get_user_subscription_status_trial(client, mock_db):
    # Prepare test data
    test_data = {"user_id": 123456789}
    
    # Mock user without subscription but with trial attempts
    mock_user = MagicMock()
    mock_user.subscription = None
    
    mock_db["select_user"].return_value = mock_user
    mock_db["check_user_subscription"].return_value = False
    mock_db["get_trial_notify_attempts"].return_value = 3
    
    # Make the request
    response = client.post("/api/user/subscription-status", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    data = response.json()
    assert data["success"] == True
    assert data["status"] == "trial_active"
    assert data["has_subscription"] == False
    assert data["subscription_expires"] is None
    assert data["trial_attempts"] == 3

def test_get_user_subscription_status_expired(client, mock_db):
    # Prepare test data
    test_data = {"user_id": 123456789}
    
    # Mock user with expired subscription
    mock_user = MagicMock()
    mock_user.subscription = datetime.utcnow() - timedelta(days=1)
    
    mock_db["select_user"].return_value = mock_user
    mock_db["check_user_subscription"].return_value = False
    mock_db["get_trial_notify_attempts"].return_value = 0
    
    # Make the request
    response = client.post("/api/user/subscription-status", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    data = response.json()
    assert data["success"] == True
    assert data["status"] == "subscription_expired"
    assert data["has_subscription"] == False
    assert data["subscription_expires"] is not None

def test_get_user_subscription_status_missing_user_id(client, mock_db):
    # Test missing user_id
    response = client.post("/api/user/subscription-status", json={})
    
    assert response.status_code == 200
    data = response.json()
    assert data["success"] == False
    assert "user_id is required" in data["error"]

def test_get_user_subscription_status_user_not_found(client, mock_db):
    # Prepare test data
    test_data = {"user_id": 999999999}
    
    # Mock no user found
    mock_db["select_user"].return_value = None
    
    # Make the request
    response = client.post("/api/user/subscription-status", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    data = response.json()
    assert data["success"] == False
    assert "User not found" in data["error"]

# Test the /api/getstory endpoint with empty username validation
def test_get_story_empty_username(client, mock_db):
    # Test empty username
    test_data = {
        "user_id": 123456789,
        "searched_username": ""
    }
    
    response = client.post("/api/getstory", json=test_data)
    
    assert response.status_code == 200
    data = response.json()
    assert "error" in data
    assert data["status"] == "invalid_input"
    assert "Username cannot be empty" in data["error"]

def test_get_story_whitespace_username(client, mock_db):
    # Test whitespace-only username
    test_data = {
        "user_id": 123456789,
        "searched_username": "   "
    }
    
    response = client.post("/api/getstory", json=test_data)
    
    assert response.status_code == 200
    data = response.json()
    assert "error" in data
    assert data["status"] == "invalid_input"
    assert "Username cannot be empty" in data["error"]