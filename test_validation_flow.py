"""
test_validation_flow.py
-----------------------
Test suite for the refined input validation logic and booking flow.

Tests:
1. validate_booking_date() function behavior
2. is_duplicate_booking() function behavior
3. Context-aware validation gate in get_bot_response()
"""

import unittest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

from utils.validator import validate_booking_date, is_valid_input


class TestValidateBookingDate(unittest.TestCase):
    """Test the validate_booking_date function."""

    def test_valid_future_date(self):
        """Should accept a valid future date."""
        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        is_valid, error_msg = validate_booking_date(tomorrow)
        self.assertTrue(is_valid)
        self.assertIsNone(error_msg)

    def test_valid_today(self):
        """Should accept today's date."""
        today = datetime.now().strftime("%Y-%m-%d")
        is_valid, error_msg = validate_booking_date(today)
        self.assertTrue(is_valid)
        self.assertIsNone(error_msg)

    def test_past_date(self):
        """Should reject past dates."""
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        is_valid, error_msg = validate_booking_date(yesterday)
        self.assertFalse(is_valid)
        self.assertIn("past", error_msg.lower())

    def test_invalid_format_missing_month(self):
        """Should reject dates with missing components."""
        is_valid, error_msg = validate_booking_date("2025-1-05")
        self.assertFalse(is_valid)
        self.assertIn("format", error_msg.lower())

    def test_invalid_format_wrong_separator(self):
        """Should reject dates with wrong separators."""
        is_valid, error_msg = validate_booking_date("2025/11/05")
        self.assertFalse(is_valid)
        self.assertIn("format", error_msg.lower())

    def test_invalid_month(self):
        """Should reject invalid month values."""
        is_valid, error_msg = validate_booking_date("2025-13-05")
        self.assertFalse(is_valid)
        self.assertIn("format", error_msg.lower())

    def test_invalid_day(self):
        """Should reject invalid day values."""
        is_valid, error_msg = validate_booking_date("2025-11-32")
        self.assertFalse(is_valid)
        self.assertIn("format", error_msg.lower())

    def test_empty_string(self):
        """Should reject empty strings."""
        is_valid, error_msg = validate_booking_date("")
        self.assertFalse(is_valid)

    def test_whitespace_handling(self):
        """Should strip whitespace before validation."""
        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        is_valid, error_msg = validate_booking_date(f"  {tomorrow}  ")
        self.assertTrue(is_valid)
        self.assertIsNone(error_msg)


class TestInputValidationContextAwareness(unittest.TestCase):
    """Test that general input validation still works for non-booking contexts."""

    def test_gibberish_rejected(self):
        """Should reject gibberish input when NOT in booking date step."""
        gibberish = "zzzzzzzzzzzzz"  # Excessive repetition
        is_valid = is_valid_input(gibberish)
        self.assertFalse(is_valid)

    def test_date_like_rejected_in_general_chat(self):
        """Should reject date-like input (no alpha chars) in general chat."""
        date_string = "2025-11-05"
        is_valid = is_valid_input(date_string)
        self.assertFalse(is_valid)

    def test_normal_message_accepted(self):
        """Should accept normal messages in general chat."""
        normal_message = "What tour packages do you have?"
        is_valid = is_valid_input(normal_message)
        self.assertTrue(is_valid)

    def test_message_with_numbers_accepted(self):
        """Should accept reasonable messages with numbers."""
        message_with_numbers = "I want a tour for 2 people"
        is_valid = is_valid_input(message_with_numbers)
        self.assertTrue(is_valid)


class TestIsDuplicateBooking(unittest.TestCase):
    """Test the is_duplicate_booking function."""

    @patch('database.db_queries.get_connection')
    def test_no_duplicate_when_empty_db(self, mock_get_conn):
        """Should return False when no bookings exist."""
        mock_conn = MagicMock()
        mock_get_conn.return_value.__enter__.return_value = mock_conn

        # Setup mock for package lookup
        mock_pkg = MagicMock()
        mock_pkg.__getitem__.side_effect = lambda key: 1 if key == 'id' else None
        mock_conn.execute.return_value.fetchone.side_effect = [mock_pkg, MagicMock(__getitem__=lambda self, k: 0 if k == 'count' else None)]

        from database.db_queries import is_duplicate_booking
        result = is_duplicate_booking(1, "Test Package", "2025-11-05")
        self.assertFalse(result)

    @patch('database.db_queries.get_connection')
    def test_duplicate_found(self, mock_get_conn):
        """Should return True when a duplicate booking exists."""
        mock_conn = MagicMock()
        mock_get_conn.return_value.__enter__.return_value = mock_conn

        # Setup mock for package lookup
        mock_pkg = MagicMock()
        mock_pkg.__getitem__ = lambda self, key: 1 if key == 'id' else None
        
        # Setup mock for duplicate check
        mock_result = MagicMock()
        mock_result.__getitem__ = lambda self, key: 1 if key == 'count' else None
        
        mock_conn.execute.return_value.fetchone.side_effect = [mock_pkg, mock_result]

        from database.db_queries import is_duplicate_booking
        result = is_duplicate_booking(1, "Test Package", "2025-11-05")
        self.assertTrue(result)


class TestBookingFlowIntegration(unittest.TestCase):
    """Test the integrated booking flow with validation."""

    def test_date_validation_in_booking_step(self):
        """Test that handle_booking_step uses validate_booking_date."""
        from controller import handle_booking_step, _wrap_text

        state = {
            "current_step": "travel_date",
            "data": {
                "user_id": 1,
                "package_name": "Test Package",
                "customer_name": "John Doe",
                "email": "john@example.com"
            }
        }

        # Test with past date
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        reply, updated_state = handle_booking_step(state, yesterday)
        
        reply_dict = reply if isinstance(reply, dict) else _wrap_text(reply)
        self.assertIn("past", reply_dict["message"].lower())

        # Test with future date (should pass date validation)
        # Note: This test would require mocking is_duplicate_booking
        tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
        with patch('database.db_queries.is_duplicate_booking', return_value=False):
            reply, updated_state = handle_booking_step(state, tomorrow)
            # Should move to next step, not return an error
            self.assertEqual(updated_state["current_step"], "pax_count")


if __name__ == "__main__":
    unittest.main()
