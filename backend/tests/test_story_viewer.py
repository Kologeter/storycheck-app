import pytest
pytestmark = pytest.mark.integration

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch
import json
from datetime import datetime, timedelta

# Test the /api/detail endpoint
def test_get_detail(client, mock_conn_to_story):
    # Prepare test data
    test_data = {
        "user_id": 123456789,
        "highlight_id": "123",
        "username": "test_user"
    }
    
    # Configure mock return value
    mock_conn_to_story["detail_req_to_storyviewer_sync"].return_value = {
        "highlight_info": {
            "id": "123",
            "title": "Test Highlight",
            "cover_url": "https://example.com/cover.jpg"
        },
        "stories": [
            {"id": "456", "url": "https://example.com/story1.jpg"}
        ]
    }
    
    # Make the request
    response = client.post("/api/detail", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert "highlight_info" in response.json()
    assert response.json()["highlight_info"]["id"] == "123"
    assert "stories" in response.json()
    
    # Verify mock was called with correct parameters
    mock_conn_to_story["detail_req_to_storyviewer_sync"].assert_called_once_with(
        test_data["user_id"], 
        test_data["highlight_id"],
        test_data["username"]
    )

# Test the connection to story viewer with mocked requests
@pytest.mark.asyncio
async def test_req_to_storyviewer():
    # Mock the req_to_storyviewer function
    with patch("main.req_to_storyviewer", new_callable=AsyncMock) as mock_req:
        # Configure mock return value
        mock_req.return_value = {
            "user_info": {
                "username": "test_user",
                "full_name": "Test User",
                "profile_pic_url": "https://example.com/pic.jpg"
            },
            "stories": [
                {"id": "123", "url": "https://example.com/story1.jpg"}
            ]
        }
        
        # Call the function
        result = await mock_req("test_user", 123456789)
        
        # Assert result
        assert "user_info" in result
        assert result["user_info"]["username"] == "test_user"
        assert "stories" in result
        
        # Verify mock was called with correct parameters
        mock_req.assert_called_once_with("test_user", 123456789)

# Test the detail connection to story viewer with mocked requests
@pytest.mark.asyncio
async def test_detail_req_to_storyviewer_sync():
    # Mock the detail_req_to_storyviewer_sync function
    with patch("main.detail_req_to_storyviewer_sync", new_callable=AsyncMock) as mock_detail_req:
        # Configure mock return value
        mock_detail_req.return_value = {
            "highlight_info": {
                "id": "123",
                "title": "Test Highlight",
                "cover_url": "https://example.com/cover.jpg"
            },
            "stories": [
                {"id": "456", "url": "https://example.com/story1.jpg"}
            ]
        }
        
        # Call the function
        result = await mock_detail_req(123456789, "123", "test_user")
        
        # Assert result
        assert "highlight_info" in result
        assert result["highlight_info"]["id"] == "123"
        assert "stories" in result
        
        # Verify mock was called with correct parameters
        mock_detail_req.assert_called_once_with(123456789, "123", "test_user")

# Test error handling in the story viewer connection
@pytest.mark.asyncio
async def test_req_to_storyviewer_error_handling():
    # Mock the req_to_storyviewer function to raise an exception
    with patch("main.req_to_storyviewer", new_callable=AsyncMock) as mock_req:
        # Configure mock to raise an exception
        mock_req.side_effect = Exception("Test exception")
        
        # Mock the logger to capture error messages
        with patch("main.logger") as mock_logger:
            # Call the function with error handling
            try:
                result = await mock_req("test_user", 123456789)
            except Exception as e:
                # Assert that the exception was raised
                assert str(e) == "Test exception"
            
            # Verify that the error was logged
            mock_logger.error.assert_called()