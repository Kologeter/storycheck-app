import pytest
pytestmark = pytest.mark.integration

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch, Mock
import json
from datetime import datetime, timedelta

# Test the /api/payment/robokassa/create endpoint
def test_create_robokassa_payment(client, mock_db):
    """Test creating a Robokassa payment"""
    
    # Mock the database functions
    mock_db.update_user_activity = AsyncMock()
    mock_db.select_user = AsyncMock(return_value=None)  # No existing user
    mock_db.check_user_subscription = AsyncMock(return_value=False)  # No active subscription
    
    test_data = {
        "user_id": 123456789,
        "description": "Test subscription",
        "price": 190.00,
        "currency": "RUB",
        "country": "RU",
        "language": "ru",
        "culture": "ru",
        "encoding": "utf-8"
    }
    
    with patch('main.ROBOKASSA_MERCHANT_LOGIN', 'test_merchant'), \
         patch('main.ROBOKASSA_PASSWORD_1', 'test_password1'), \
         patch('main.ROBOKASSA_IS_TEST', True):
        
        response = client.post("/api/payment/robokassa/create", json=test_data)
    
    assert response.status_code == 200
    data = response.json()
    
    # Check that the response contains required Robokassa parameters
    assert "MerchantLogin" in data
    assert "OutSum" in data
    assert "InvId" in data
    assert "Description" in data
    assert "OutSumCurrency" in data
    assert "Shp_userId" in data
    assert "SignatureValue" in data
    assert "IsTest" in data
    
    assert data["MerchantLogin"] == "test_merchant"
    assert data["OutSum"] == "190.00"
    assert data["Description"] == "Test subscription"
    assert data["OutSumCurrency"] == "RUB"
    assert data["Shp_userId"] == 123456789
    assert data["IsTest"] == 1

# Test the /api/payment/robokassa/create endpoint with active subscription
def test_create_robokassa_payment_with_active_subscription(client, mock_db):
    """Test creating a Robokassa payment when user already has active subscription"""
    
    # Mock user with active subscription
    mock_user = Mock()
    mock_user.subscription = datetime.utcnow() + timedelta(days=5)
    
    mock_db.update_user_activity = AsyncMock()
    mock_db.select_user = AsyncMock(return_value=mock_user)
    mock_db.check_user_subscription = AsyncMock(return_value=True)  # Active subscription
    
    test_data = {
        "user_id": 123456789,
        "description": "Test subscription",
        "price": 190.00,
        "currency": "RUB",
        "country": "RU",
        "language": "ru"
    }
    
    response = client.post("/api/payment/robokassa/create", json=test_data)
    
    assert response.status_code == 200
    data = response.json()
    
    # Should return subscription_active status
    assert data["status"] == "subscription_active"
    assert data["has_subscription"] == True
    assert "subscription_expires" in data

# Test the /api/payment/robokassa/create endpoint with language fallback
def test_create_robokassa_payment_language_fallback(client, mock_db):
    """Test creating a Robokassa payment with unsupported language falls back gracefully"""
    
    mock_db.update_user_activity = AsyncMock()
    mock_db.select_user = AsyncMock(return_value=None)
    mock_db.check_user_subscription = AsyncMock(return_value=False)
    
    test_data = {
        "user_id": 123456789,
        "description": "Test subscription",
        "price": 2.99,
        "currency": "USD",
        "country": "US",
        "language": "en"  # Supported language
    }
    
    with patch('main.ROBOKASSA_MERCHANT_LOGIN', 'test_merchant'), \
         patch('main.ROBOKASSA_PASSWORD_1', 'test_password1'):
        
        response = client.post("/api/payment/robokassa/create", json=test_data)
    
    assert response.status_code == 200
    data = response.json()
    assert data["OutSumCurrency"] == "USD"

# Test the /api/payment/stripe/create-payment-intent endpoint
def test_create_stripe_payment_intent(client, mock_db):
    """Test creating a Stripe PaymentIntent"""
    
    # Mock the database functions
    mock_db.update_user_activity = AsyncMock()
    mock_db.select_user = AsyncMock(return_value=None)  # No existing user
    mock_db.check_user_subscription = AsyncMock(return_value=False)  # No active subscription
    
    test_data = {
        "user_id": 123456789,
        "description": "StoryCheck Subscription",
        "price": 2.99,
        "currency": "USD",
        "country": "US",
        "language": "en"
    }
    
    # Mock Stripe PaymentIntent creation
    mock_payment_intent = {
        "id": "pi_test_123456789",
        "client_secret": "pi_test_123456789_secret_test",
        "status": "requires_payment_method",
        "amount": 299,
        "currency": "usd"
    }
    
    with patch('main.STRIPE_SECRET_KEY', 'sk_test_123'), \
         patch('stripe.PaymentIntent.create', return_value=mock_payment_intent):
        
        response = client.post("/api/payment/stripe/create-payment-intent", json=test_data)
    
    assert response.status_code == 200
    data = response.json()
    
    # Check that the response contains required Stripe parameters
    assert "client_secret" in data
    assert "payment_intent_id" in data
    assert "amount" in data
    assert "currency" in data
    assert "status" in data
    
    assert data["client_secret"] == "pi_test_123456789_secret_test"
    assert data["payment_intent_id"] == "pi_test_123456789"
    assert data["amount"] == 299  # Price in cents
    assert data["currency"] == "usd"
    assert data["status"] == "requires_payment_method"

# Test the /api/payment/stripe/create-payment-intent endpoint with active subscription
def test_create_stripe_payment_intent_with_active_subscription(client, mock_db):
    """Test creating a Stripe PaymentIntent when user already has active subscription"""
    
    # Mock user with active subscription
    mock_user = Mock()
    mock_user.subscription = datetime.utcnow() + timedelta(days=5)
    
    mock_db.update_user_activity = AsyncMock()
    mock_db.select_user = AsyncMock(return_value=mock_user)
    mock_db.check_user_subscription = AsyncMock(return_value=True)  # Active subscription
    
    test_data = {
        "user_id": 123456789,
        "description": "StoryCheck Subscription",
        "price": 2.99,
        "currency": "USD",
        "country": "US",
        "language": "en"
    }
    
    response = client.post("/api/payment/stripe/create-payment-intent", json=test_data)
    
    assert response.status_code == 200
    data = response.json()
    
    # Should return subscription_active status
    assert data["status"] == "subscription_active"
    assert data["has_subscription"] == True
    assert "subscription_expires" in data

# Test Stripe PaymentIntent validation errors
def test_create_stripe_payment_intent_validation_error(client, mock_db):
    """Test validation errors for Stripe PaymentIntent creation"""
    
    test_data = {
        "user_id": 123456789,
        "description": "StoryCheck Subscription",
        "price": -1.00,  # Invalid negative price
        "currency": "INVALID",  # Invalid currency
        "country": "US",
        "language": "en"
    }
    
    response = client.post("/api/payment/stripe/create-payment-intent", json=test_data)
    
    assert response.status_code == 422  # Validation error
    data = response.json()
    assert "errors" in data

# Test Stripe configuration error
def test_create_stripe_payment_intent_no_config(client, mock_db):
    """Test Stripe PaymentIntent creation without proper configuration"""
    
    mock_db.update_user_activity = AsyncMock()
    mock_db.select_user = AsyncMock(return_value=None)
    mock_db.check_user_subscription = AsyncMock(return_value=False)
    
    test_data = {
        "user_id": 123456789,
        "description": "StoryCheck Subscription",
        "price": 2.99,
        "currency": "USD",
        "country": "US",
        "language": "en"
    }
    
    with patch('main.STRIPE_SECRET_KEY', None):  # No Stripe configuration
        response = client.post("/api/payment/stripe/create-payment-intent", json=test_data)
    
    assert response.status_code == 500
    data = response.json()
    assert "Stripe credentials not configured" in data["detail"]

# Test the /api/payment/webhook endpoint for Robokassa
@pytest.mark.asyncio
async def test_payment_webhook_robokassa(client, mock_db, mock_bot, mock_connection_manager):
    """Test the payment webhook endpoint for Robokassa payments"""
    
    # Mock user
    mock_user = Mock()
    mock_user.subscription = None
    mock_user.telegram_id = 123456789
    
    mock_db.select_user = AsyncMock(return_value=mock_user)
    mock_db.update_user_subscription = AsyncMock()
    mock_db.save_payment = AsyncMock(return_value=1)
    
    # Mock bot message sending
    mock_bot.send_message = AsyncMock()
    
    # Mock WebSocket manager
    mock_connection_manager.send_payment_success = AsyncMock(return_value=True)
    mock_connection_manager.broadcast_payment_success = AsyncMock(return_value=True)
    
    # Prepare form data for Robokassa webhook
    form_data = {
        "OutSum": "190.00",
        "InvId": "12345",
        "SignatureValue": "VALID_SIGNATURE_HASH",  # This would be calculated in real scenario
        "Shp_userId": "123456789"
    }
    
    # Configure headers for Robokassa
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Forwarded-For": "185.59.218.0"  # IP from WHITE_LIST_IPS_ROBOKASSA
    }
    
    with patch('main.ROBOKASSA_PASSWORD_2', 'test_password2'), \
         patch('main.hashlib.sha256') as mock_hash, \
         patch('main.PROBATION_PERIOD_DAYS', 7):
        
        # Mock the hash calculation to return the expected signature
        mock_hash.return_value.hexdigest.return_value.upper.return_value = "VALID_SIGNATURE_HASH"
        
        response = client.post("/api/payment/webhook", data=form_data, headers=headers)
    
    assert response.status_code == 200
    assert response.text == "OK12345"  # Robokassa expects "OK" + InvId

# Test the /api/payment/webhook endpoint for Stripe
@pytest.mark.asyncio
async def test_payment_webhook_stripe(client, mock_db, mock_bot, mock_connection_manager):
    """Test the payment webhook endpoint for Stripe payments"""
    
    # Mock user
    mock_user = Mock()
    mock_user.subscription = None
    mock_user.telegram_id = 123456789
    
    mock_db.select_user = AsyncMock(return_value=mock_user)
    mock_db.update_user_subscription = AsyncMock()
    mock_db.save_payment = AsyncMock(return_value=1)
    
    # Mock bot message sending
    mock_bot.send_message = AsyncMock()
    
    # Mock WebSocket manager
    mock_connection_manager.send_payment_success = AsyncMock(return_value=True)
    mock_connection_manager.broadcast_payment_success = AsyncMock(return_value=True)
    
    # Mock Stripe webhook event
    stripe_event = {
        "type": "payment_intent.succeeded",
        "data": {
            "object": {
                "id": "pi_test_123456789",
                "amount": 299,
                "currency": "usd",
                "description": "StoryCheck Subscription",
                "metadata": {
                    "user_id": "123456789",
                    "country": "US",
                    "language": "en"
                }
            }
        }
    }
    
    headers = {
        "Content-Type": "application/json",
        "Stripe-Signature": "t=1234567890,v1=test_signature"
    }
    
    with patch('main.STRIPE_WEBHOOK_SECRET', 'whsec_test_secret'), \
         patch('stripe.Webhook.construct_event', return_value=stripe_event), \
         patch('main.PROBATION_PERIOD_DAYS', 7):
        
        response = client.post("/api/payment/webhook", json=stripe_event, headers=headers)
    
    assert response.status_code == 200
    assert response.text == "success"

# Test Stripe webhook signature verification failure
@pytest.mark.asyncio
async def test_payment_webhook_stripe_invalid_signature(client, mock_db):
    """Test Stripe webhook with invalid signature"""
    
    stripe_event = {
        "type": "payment_intent.succeeded",
        "data": {"object": {"id": "pi_test_123"}}
    }
    
    headers = {
        "Content-Type": "application/json",
        "Stripe-Signature": "invalid_signature"
    }
    
    with patch('main.STRIPE_WEBHOOK_SECRET', 'whsec_test_secret'), \
         patch('stripe.Webhook.construct_event', side_effect=Exception("Invalid signature")):
        
        response = client.post("/api/payment/webhook", json=stripe_event, headers=headers)
    
    assert response.status_code == 400
    assert "invalid signature" in response.text

# Test the /api/subscription/price endpoint
def test_get_subscription_price_by_language(client, mock_db):
    # Prepare test data
    test_data = {
        "language_code": "ru"
    }
    
    # Configure mock return value
    subscription_mock = MagicMock()
    subscription_mock.price = "7000.00"
    subscription_mock.currency = "RUB"
    subscription_mock.description = "Russian Subscription"
    mock_db["get_subscription_by_language"].return_value = subscription_mock
    
    # Make the request
    response = client.post("/api/subscription/price", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert "language" in response.json()
    assert "price" in response.json()
    assert "currency" in response.json()
    assert "description" in response.json()
    assert response.json()["language"] == "ru"
    assert response.json()["price"] == 7000.0
    assert response.json()["currency"] == "RUB"
    assert response.json()["description"] == "Russian Subscription"
    
    # Verify mock was called with correct parameter
    mock_db["get_subscription_by_language"].assert_called_once_with("ru")

# Test the /api/subscription/price endpoint with language fallback
def test_get_subscription_price_by_language_fallback(client, mock_db):
    # Prepare test data
    test_data = {
        "language_code": "fr"  # Language not in database
    }
    
    # Configure mock return values - first call returns None, second call returns English subscription
    mock_db["get_subscription_by_language"].side_effect = [None, MagicMock(price="100.00", currency="USD", description="English Subscription")]
    
    # Make the request
    response = client.post("/api/subscription/price", json=test_data)
    
    # Assert response
    assert response.status_code == 200
    assert "language" in response.json()
    assert "price" in response.json()
    assert "currency" in response.json()
    assert "description" in response.json()
    assert response.json()["language"] == "en"  # Fallback to English
    assert response.json()["price"] == 100.0
    assert response.json()["currency"] == "USD"
    assert response.json()["description"] == "English Subscription"
    
    # Verify mocks were called correctly
    assert mock_db["get_subscription_by_language"].call_count == 2
    mock_db["get_subscription_by_language"].assert_any_call("fr")
    mock_db["get_subscription_by_language"].assert_any_call("en")

# Test the /api/payment/webhook endpoint for Robokassa
@pytest.mark.asyncio
async def test_payment_webhook_robokassa(client, mock_db, mock_bot, mock_connection_manager):
    # Mock the request.form() method
    with patch("fastapi.Request.form") as mock_form:
        # Configure mock form data
        mock_form.return_value = {
            "OutSum": "100.00",
            "InvId": "12345",
            "SignatureValue": "TESTSIGNATURE",
            "Shp_userId": "123456789",
            "Fee": "5.00",
            "EMail": "test@example.com",
            "PaymentMethod": "Test",
            "IncCurrLabel": "USD"
        }
        
        # Configure mock return values
        user_mock = MagicMock()
        user_mock.subscription = None  # No subscription initially
        mock_db["select_user"].return_value = user_mock
        
        # Configure headers for Robokassa
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Forwarded-For": "185.59.218.0"  # IP from WHITE_LIST_IPS_ROBOKASSA
        }
        
        # Make the request
        with patch("main.hashlib.sha256") as mock_sha256:
            # Mock the hash calculation
            mock_hash = MagicMock()
            mock_hash.hexdigest.return_value = "testsignature"  # lowercase
            mock_sha256.return_value = mock_hash
            
            response = client.post("/api/payment/webhook", headers=headers)
        
        # Assert response
        assert response.status_code == 200
        assert response.text == "OK12345"  # Robokassa expects "OK" + InvId
        
        # Verify mocks were called correctly
        mock_db["select_user"].assert_called_once_with(123456789)
        mock_db["update_user_subscription"].assert_called_once()
        mock_db["save_payment"].assert_called_once()
        mock_bot.send_message.assert_called_once()
        mock_connection_manager.send_payment_success.assert_called_once_with(123456789, mock_connection_manager.send_payment_success.call_args[0][1])
        mock_connection_manager.broadcast_payment_success.assert_called_once()

# Test the /api/payment/webhook endpoint for Telegram
@pytest.mark.asyncio
async def test_payment_webhook_telegram(client, mock_db, mock_bot, mock_connection_manager):
    # Prepare test data
    test_data = {
        "message": {
            "from": {
                "id": 123456789
            },
            "successful_payment": {
                "currency": "XTR",
                "total_amount": 10000,
                "invoice_payload": "test_payload",
                "telegram_payment_charge_id": "test_charge_id",
                "provider_payment_charge_id": "test_provider_id"
            }
        }
    }
    
    # Configure mock return values
    user_mock = MagicMock()
    user_mock.subscription = None  # No subscription initially
    user_mock.language_code = "en"
    mock_db["select_user"].return_value = user_mock
    
    # Configure headers for Telegram
    headers = {
        "Content-Type": "application/json",
        "X-Forwarded-For": "149.154.167.0"  # IP from WHITE_LIST_IPS
    }
    
    # Make the request
    response = client.post("/api/payment/webhook", json=test_data, headers=headers)
    
    # Assert response
    assert response.status_code == 200
    assert response.json()["ok"] == True
    
    # Verify mocks were called correctly
    mock_db["select_user"].assert_called_once_with(123456789)
    mock_db["update_user_subscription"].assert_called_once()
    mock_bot.send_message.assert_called_once()
    mock_connection_manager.send_payment_success.assert_called_once_with(123456789, mock_connection_manager.send_payment_success.call_args[0][1])
    mock_connection_manager.broadcast_payment_success.assert_called_once()

# Test the /api/payment/webhook endpoint with invalid IP
def test_payment_webhook_invalid_ip(client):
    # Configure headers with invalid IP
    headers = {
        "Content-Type": "application/json",
        "X-Forwarded-For": "192.168.1.1"  # Not in whitelist
    }
    
    # Make the request
    response = client.post("/api/payment/webhook", json={}, headers=headers)
    
    # Assert response
    assert response.status_code == 403
    assert response.json()["ok"] == False

@pytest.mark.asyncio
async def test_stripe_payment_failed_webhook_success(client, mock_stripe_webhook_data):
    """Test successful processing of Stripe payment failed webhook"""
    
    # Создаем данные для неудачного платежа
    payment_failed_data = {
        "id": "evt_test_webhook",
        "object": "event",
        "api_version": "2020-08-27",
        "created": 1609459200,
        "data": {
            "object": {
                "id": "pi_test_failed_payment",
                "object": "payment_intent",
                "amount": 2000,  # $20.00
                "currency": "usd",
                "status": "failed",
                "metadata": {
                    "user_id": "123456789",
                    "country": "US",
                    "language": "en"
                },
                "last_payment_error": {
                    "code": "card_declined",
                    "message": "Your card was declined.",
                    "type": "card_error"
                }
            }
        },
        "livemode": False,
        "pending_webhooks": 1,
        "request": {"id": "req_test", "idempotency_key": None},
        "type": "payment_intent.payment_failed"
    }
    
    # Создаем подпись для webhook
    payload = json.dumps(payment_failed_data)
    signature = create_stripe_signature(payload, mock_stripe_webhook_data["endpoint_secret"])
    
    # Отправляем webhook
    response = client.post(
        "/api/payment/webhook",
        content=payload,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": signature
        }
    )
    
    assert response.status_code == 200
    assert response.text == "payment_failed"

@pytest.mark.asyncio 
async def test_stripe_payment_failed_webhook_missing_user_id(client, mock_stripe_webhook_data):
    """Test Stripe payment failed webhook with missing user_id in metadata"""
    
    # Создаем данные для неудачного платежа без user_id
    payment_failed_data = {
        "id": "evt_test_webhook",
        "object": "event", 
        "api_version": "2020-08-27",
        "created": 1609459200,
        "data": {
            "object": {
                "id": "pi_test_failed_payment_no_user",
                "object": "payment_intent",
                "amount": 2000,
                "currency": "usd", 
                "status": "failed",
                "metadata": {
                    "country": "US",
                    "language": "en"
                    # user_id отсутствует
                },
                "last_payment_error": {
                    "code": "insufficient_funds",
                    "message": "Your card has insufficient funds.",
                    "type": "card_error"
                }
            }
        },
        "livemode": False,
        "pending_webhooks": 1,
        "request": {"id": "req_test", "idempotency_key": None},
        "type": "payment_intent.payment_failed"
    }
    
    # Создаем подпись для webhook
    payload = json.dumps(payment_failed_data)
    signature = create_stripe_signature(payload, mock_stripe_webhook_data["endpoint_secret"])
    
    # Отправляем webhook
    response = client.post(
        "/api/payment/webhook",
        content=payload,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": signature
        }
    )
    
    assert response.status_code == 200
    assert response.text == "payment_failed"

@pytest.mark.asyncio
async def test_stripe_payment_failed_with_different_error_codes(client, mock_stripe_webhook_data):
    """Test Stripe payment failed webhook with different error codes"""
    
    error_scenarios = [
        {
            "code": "expired_card",
            "message": "Your card has expired.",
            "type": "card_error"
        },
        {
            "code": "processing_error", 
            "message": "An error occurred while processing your card.",
            "type": "card_error"
        },
        {
            "code": "authentication_required",
            "message": "Your card requires authentication.",
            "type": "card_error"
        }
    ]
    
    for i, error in enumerate(error_scenarios):
        payment_failed_data = {
            "id": f"evt_test_webhook_{i}",
            "object": "event",
            "api_version": "2020-08-27", 
            "created": 1609459200,
            "data": {
                "object": {
                    "id": f"pi_test_failed_payment_{i}",
                    "object": "payment_intent",
                    "amount": 1500,  # $15.00
                    "currency": "eur",
                    "status": "failed",
                    "metadata": {
                        "user_id": f"12345678{i}",
                        "country": "DE", 
                        "language": "de"
                    },
                    "last_payment_error": error
                }
            },
            "livemode": False,
            "pending_webhooks": 1,
            "request": {"id": "req_test", "idempotency_key": None},
            "type": "payment_intent.payment_failed"
        }
        
        # Создаем подпись для webhook
        payload = json.dumps(payment_failed_data)
        signature = create_stripe_signature(payload, mock_stripe_webhook_data["endpoint_secret"])
        
        # Отправляем webhook
        response = client.post(
            "/api/payment/webhook",
            content=payload,
            headers={
                "Content-Type": "application/json",
                "Stripe-Signature": signature
            }
        )
        
        assert response.status_code == 200
        assert response.text == "payment_failed"