"""
Utility functions for data normalization and processing
"""

import uuid
import re


def generate_uuid():
    """Generate a UUID v4"""
    return str(uuid.uuid4())


def normalize_phone_e164(phone):
    """
    Normalize phone number to E.164 format
    
    Args:
        phone: Raw phone number string
    
    Returns:
        E.164 formatted phone or None if invalid
    """
    if not phone or not isinstance(phone, str):
        return None
    
    # Remove all non-digit characters
    digits = re.sub(r'\D', '', phone)
    
    # If empty, return None
    if len(digits) == 0:
        return None
    
    # Handle US/Canada numbers (10 digits or 11 starting with 1)
    if len(digits) == 10:
        return '+1' + digits
    elif len(digits) == 11 and digits[0] == '1':
        return '+' + digits
    
    # For international numbers, assume they start with country code
    if len(digits) >= 10 and len(digits) <= 15:
        return '+' + digits
    
    return None


def normalize_email(email):
    """
    Normalize email address
    
    Args:
        email: Raw email string
    
    Returns:
        Normalized email (lowercase, trimmed) or None
    """
    if not email or not isinstance(email, str):
        return None
    
    normalized = email.strip().lower()
    
    # Basic email validation
    if len(normalized) == 0 or '@' not in normalized:
        return None
    
    return normalized


def normalize_name(name):
    """
    Normalize name for deduplication
    
    Args:
        name: Raw name string
    
    Returns:
        Normalized name (lowercase, trimmed, extra spaces removed)
    """
    if not name or not isinstance(name, str):
        return ''
    
    return ' '.join(name.strip().lower().split())


def parse_age(age_text):
    """
    Parse age text into numeric value
    
    Args:
        age_text: Age string like "8 ans", "3.5y", "10"
    
    Returns:
        Numeric age or None if cannot parse
    """
    if not age_text or not isinstance(age_text, str):
        return None
    
    # Remove common suffixes: ans, y, years, year, yrs
    cleaned = re.sub(r'\s*(ans|y|years|year|yrs)\s*', '', age_text.strip().lower())
    
    # Try to extract first number (handles decimals)
    match = re.match(r'^(\d+\.?\d*)', cleaned)
    if match:
        try:
            age = float(match.group(1))
            if 0 <= age <= 120:
                return age
        except ValueError:
            pass
    
    return None


def parse_multiple_ages(age_text):
    """
    Parse multiple ages from text like "10 and 7", "6,8", "6-7"
    
    Args:
        age_text: Age string
    
    Returns:
        List of parsed ages
    """
    if not age_text or not isinstance(age_text, str):
        return []
    
    ages = []
    separators = [',', ' and ', ' & ', ' + ', ' / ', ';']
    
    text = age_text.strip()
    
    # Check for ranges like "6-7" (treat as single age, take first)
    range_match = re.match(r'^(\d+\.?\d*)\s*-\s*(\d+\.?\d*)', text)
    if range_match:
        age = parse_age(range_match.group(1))
        if age is not None:
            return [age]
    
    # Split by separators
    for sep in separators:
        if sep in text:
            parts = text.split(sep)
            for part in parts:
                age = parse_age(part.strip())
                if age is not None:
                    ages.append(age)
            break  # Only split on first matching separator
    
    # If no separator found, try to parse as single age
    if len(ages) == 0:
        age = parse_age(text)
        if age is not None:
            ages.append(age)
    
    return ages


def parse_student_names(student_text):
    """
    Parse student names from text
    
    Args:
        student_text: Student field text
    
    Returns:
        List of student names
    """
    if not student_text or not isinstance(student_text, str):
        return []
    
    # Ignore common non-name tokens
    ignore_tokens = ['kids', 'n/a', 'na', 'none', 'child', 'children']
    
    # Split by common separators
    separators = [',', ' and ', ' & ', ' + ', ' / ', ';']
    parts = [student_text]
    
    for sep in separators:
        if sep in student_text:
            parts = student_text.split(sep)
            break
    
    names = []
    for part in parts:
        part = part.strip()
        
        # Skip if empty, numeric-only, or in ignore list
        if len(part) == 0:
            continue
        if re.match(r'^\d+$', part):
            continue  # Numeric only
        if part.lower() in ignore_tokens:
            continue
        
        names.append(part)
    
    return names


def get_current_timestamp():
    """Get current timestamp as ISO string"""
    from datetime import datetime
    return datetime.utcnow().isoformat() + 'Z'


def format_time(time_str):
    """
    Format time string to consistent HH:MM format (24-hour)
    
    Args:
        time_str: Time string in various formats:
            - 24-hour: '17:00:00', '17:00', '9:30', '09:30:00'
            - 12-hour: '03:00 PM', '1:30 PM', '12:00 AM'
            - Excel decimal: '0.5625' (represents fraction of day)
    
    Returns:
        Formatted time string in HH:MM format (24-hour), or '-' if invalid/empty
    """
    if not time_str or time_str == '-' or time_str == '':
        return '-'
    
    time_str = str(time_str).strip()
    
    # Handle Excel decimal time (fraction of day, e.g., 0.5625 = 1:30 PM)
    try:
        decimal_time = float(time_str)
        if 0 <= decimal_time < 1:
            # Convert decimal to hours and minutes
            total_minutes = int(decimal_time * 24 * 60)
            hour = total_minutes // 60
            minute = total_minutes % 60
            return f'{hour:02d}:{minute:02d}'
    except (ValueError, TypeError):
        pass
    
    # Handle 12-hour format with AM/PM
    am_pm_match = re.match(r'^(\d{1,2}):(\d{2})\s*(AM|PM|am|pm)$', time_str, re.IGNORECASE)
    if am_pm_match:
        hour = int(am_pm_match.group(1))
        minute = am_pm_match.group(2)
        period = am_pm_match.group(3).upper()
        
        # Convert to 24-hour format
        if period == 'PM' and hour != 12:
            hour += 12
        elif period == 'AM' and hour == 12:
            hour = 0
        
        return f'{hour:02d}:{minute}'
    
    # Handle 24-hour format (HH:MM:SS, HH:MM, H:MM, etc.)
    time_match = re.match(r'^(\d{1,2}):(\d{2})(?::(\d{2}))?$', time_str)
    if time_match:
        hour = int(time_match.group(1))
        minute = time_match.group(2)
        # Format as HH:MM (24-hour format, zero-padded hour)
        return f'{hour:02d}:{minute}'
    
    # If it doesn't match expected format, return as-is
    return str(time_str)

