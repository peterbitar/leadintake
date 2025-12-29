"""
Student parsing and deduplication logic
"""

from sheets_api import SheetsClient
from util import normalize_name, parse_multiple_ages, parse_student_names, parse_age, get_current_timestamp
from sheet import get_column_index, row_to_object


def find_existing_student(client, sheet_name, parent_id, first_name, last_name):
    """
    Find existing student by parent and normalized name
    
    Args:
        client: SheetsClient instance
        sheet_name: Name of Students sheet
        parent_id: Parent ID
        first_name: Student first name
        last_name: Student last name (optional)
    
    Returns:
        Dictionary with row_index and data, or None if not found
    """
    headers = client.get_headers(sheet_name)
    rows = client.get_data_rows(sheet_name)
    
    parent_id_col_idx = get_column_index(headers, 'parent_id')
    first_name_col_idx = get_column_index(headers, 'first_name')
    last_name_col_idx = get_column_index(headers, 'last_name')
    
    if parent_id_col_idx == -1 or first_name_col_idx == -1:
        return None
    
    normalized_first_name = normalize_name(first_name or '')
    normalized_last_name = normalize_name(last_name or '')
    
    for i, row in enumerate(rows):
        # Pad row to match headers length
        while len(row) < len(headers):
            row.append('')
        
        row_parent_id = str(row[parent_id_col_idx]) if row[parent_id_col_idx] else ''
        row_first_name = normalize_name(str(row[first_name_col_idx])) if row[first_name_col_idx] else ''
        row_last_name = normalize_name(str(row[last_name_col_idx])) if row[last_name_col_idx] else ''
        
        # Must match parent
        if row_parent_id != parent_id:
            continue
        
        # Match by normalized first name
        if normalized_first_name and row_first_name == normalized_first_name:
            # If both have last names, they must match
            if normalized_last_name and row_last_name:
                if normalized_last_name == row_last_name:
                    return {
                        'row_index': i,
                        'data': row_to_object(row, headers)
                    }
            else:
                # No last name requirement, match on first name only
                return {
                    'row_index': i,
                    'data': row_to_object(row, headers)
                }
    
    return None


def upsert_student(client, sheet_name, student_data):
    """
    Upsert a student record
    
    Args:
        client: SheetsClient instance
        sheet_name: Name of Students sheet
        student_data: Dictionary with student data
    
    Returns:
        student_id string
    """
    existing = find_existing_student(
        client,
        sheet_name,
        student_data.get('parentId', ''),
        student_data.get('firstName', ''),
        student_data.get('lastName', '')
    )
    
    headers = client.get_headers(sheet_name)
    now = get_current_timestamp()
    
    if existing:
        # Update existing student
        row = existing['data']
        row_index = existing['row_index']
        
        updated_row = []
        for header in headers:
            value = row.get(header, '')
            
            if header == 'first_name':
                value = student_data.get('firstName', '') or value or ''
            elif header == 'last_name':
                value = student_data.get('lastName', '') or value or ''
            elif header == 'age_text':
                value = student_data.get('ageText', '') or value or ''
            elif header == 'age_years':
                age_years = student_data.get('ageYears')
                if age_years is not None:
                    value = age_years
                # else keep existing value
            elif header == 'program_interest':
                value = student_data.get('programInterest', '') or value or ''
            elif header == 'updated_at':
                value = now
            # Keep existing for: student_id, parent_id, created_at
        
            updated_row.append(value)
        
        # Update the row
        actual_row = row_index + 2
        range_name = f"A{actual_row}:{_col_number_to_letter(len(headers))}{actual_row}"
        client.write_range(sheet_name, range_name, [updated_row])
        
        return row.get('student_id', '')
    else:
        # Create new student
        student_id = _generate_uuid()
        new_row = []
        
        for header in headers:
            if header == 'student_id':
                new_row.append(student_id)
            elif header == 'parent_id':
                new_row.append(student_data.get('parentId', ''))
            elif header == 'first_name':
                new_row.append(student_data.get('firstName', ''))
            elif header == 'last_name':
                new_row.append(student_data.get('lastName', ''))
            elif header == 'age_text':
                new_row.append(student_data.get('ageText', ''))
            elif header == 'age_years':
                age_years = student_data.get('ageYears')
                new_row.append(age_years if age_years is not None else '')
            elif header == 'program_interest':
                new_row.append(student_data.get('programInterest', ''))
            elif header == 'created_at':
                new_row.append(now)
            elif header == 'updated_at':
                new_row.append(now)
            else:
                new_row.append('')
        
        client.append_rows(sheet_name, [new_row])
        return student_id


def parse_students_from_raw_row(raw_row):
    """
    Parse students from raw intake row
    Handles multi-age, multi-name cases
    
    Args:
        raw_row: Dictionary with raw intake row data
    
    Returns:
        List of student data dictionaries
    """
    students = []
    
    student_text = str(raw_row.get('Student', '')).strip()
    age_text = str(raw_row.get('Age', '')).strip()
    program = str(raw_row.get('Program', '')).strip()
    
    # Parse ages
    ages = parse_multiple_ages(age_text)
    
    # Parse names
    names = parse_student_names(student_text)
    
    # Determine how many students to create
    num_students = max(len(ages), len(names), 1)
    
    # Create students
    for i in range(num_students):
        first_name = ''
        last_name = ''
        age = None
        age_text_for_student = ''
        
        # Get name
        if i < len(names):
            full_name = names[i].strip()
            name_parts = full_name.split()
            first_name = name_parts[0] if name_parts else ''
            if len(name_parts) > 1:
                last_name = ' '.join(name_parts[1:])
        else:
            # Create placeholder name
            first_name = f"Student {i + 1}"
        
        # Get age
        if i < len(ages):
            age = ages[i]
            # For this specific student, try to extract their age from the original text
            if len(ages) > 1:
                # Try to match this age in the original text
                age_str = str(ages[i])
                if age_str in age_text:
                    # Find the context around this age
                    age_index = age_text.index(age_str)
                    context_start = max(0, age_index - 10)
                    context_end = min(len(age_text), age_index + len(age_str) + 10)
                    age_text_for_student = age_text[context_start:context_end].strip()
                else:
                    age_text_for_student = age_str
            else:
                age_text_for_student = age_text
        elif age_text:
            # No specific age for this student, but we have age text
            age_text_for_student = age_text
            age = parse_age(age_text)
        
        students.append({
            'firstName': first_name,
            'lastName': last_name,
            'ageText': age_text_for_student,
            'ageYears': age,
            'programInterest': program
        })
    
    return students


def get_student_by_id(client, sheet_name, student_id):
    """
    Get student by ID
    
    Args:
        client: SheetsClient instance
        sheet_name: Name of Students sheet
        student_id: Student ID
    
    Returns:
        Student dictionary or None
    """
    headers = client.get_headers(sheet_name)
    rows = client.get_data_rows(sheet_name)
    
    student_id_col_idx = get_column_index(headers, 'student_id')
    if student_id_col_idx == -1:
        return None
    
    for row in rows:
        # Pad row to match headers length
        while len(row) < len(headers):
            row.append('')
        
        if row[student_id_col_idx] and str(row[student_id_col_idx]) == student_id:
            return row_to_object(row, headers)
    
    return None


def _generate_uuid():
    """Generate UUID"""
    from util import generate_uuid
    return generate_uuid()


def _col_number_to_letter(col_num):
    """Convert column number (1-based) to letter"""
    result = ""
    while col_num > 0:
        col_num -= 1
        result = chr(65 + (col_num % 26)) + result
        col_num //= 26
    return result

