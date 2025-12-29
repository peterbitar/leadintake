"""
Update missing emails and phone numbers from Notion_clients.csv
"""

import csv
import sqlite3
from database import get_connection
from util import normalize_phone_e164, normalize_email


def read_notion_csv(filename='Old Data/Notion_Clients.csv'):
    """Read the Notion clients CSV file"""
    clients = []
    try:
        # Try UTF-8 with BOM, then regular UTF-8
        encodings = ['utf-8-sig', 'utf-8']
        for encoding in encodings:
            try:
                with open(filename, 'r', encoding=encoding) as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        clients.append(row)
                    break
            except UnicodeDecodeError:
                continue
        print(f"Read {len(clients)} rows from {filename}")
        return clients
    except FileNotFoundError:
        print(f"Error: {filename} not found")
        return []
    except Exception as e:
        print(f"Error reading {filename}: {e}")
        return []


def find_parent_by_name(first_name, last_name, conn):
    """Find parent by first and last name (fuzzy match)"""
    cursor = conn.cursor()
    
    # Normalize names
    first_name = (first_name or '').strip()
    last_name = (last_name or '').strip()
    
    # Try exact match first
    cursor.execute('''
        SELECT parent_id, first_name, last_name, primary_email, primary_phone_e164
        FROM parents
        WHERE LOWER(TRIM(first_name)) = LOWER(?)
        AND LOWER(TRIM(last_name)) = LOWER(?)
    ''', (first_name, last_name))
    
    result = cursor.fetchone()
    if result:
        return dict(result)
    
    # Try without accents/diacritics (remove accents for matching)
    # Try fuzzy match on first name only (if last name is missing)
    if not last_name:
        cursor.execute('''
            SELECT parent_id, first_name, last_name, primary_email, primary_phone_e164
            FROM parents
            WHERE LOWER(TRIM(first_name)) = LOWER(?)
        ''', (first_name,))
        
        result = cursor.fetchone()
        if result:
            return dict(result)
    
    # Try matching by partial name (handle cases like "Stephanie Salame" vs "Stephanie Salamé")
    if last_name:
        cursor.execute('''
            SELECT parent_id, first_name, last_name, primary_email, primary_phone_e164
            FROM parents
            WHERE LOWER(TRIM(first_name)) = LOWER(?)
            AND (LOWER(TRIM(last_name)) LIKE LOWER(?) OR LOWER(TRIM(last_name)) LIKE LOWER(?))
        ''', (first_name, f'{last_name}%', f'%{last_name}%'))
        
        result = cursor.fetchone()
        if result:
            return dict(result)
    
    return None


def update_parent_contact(parent_id, email, phone, conn):
    """Update parent email and/or phone if missing"""
    cursor = conn.cursor()
    updates = []
    values = []
    
    if email and email.strip():
        normalized_email = normalize_email(email)
        if normalized_email:
            # Check if email is missing or different
            cursor.execute('SELECT primary_email FROM parents WHERE parent_id = ?', (parent_id,))
            current_email = cursor.fetchone()[0]
            if not current_email or current_email.strip() == '':
                updates.append('primary_email = ?')
                values.append(normalized_email)
                print(f"  → Will update email: {normalized_email}")
    
    if phone and phone.strip():
        normalized_phone = normalize_phone_e164(phone)
        if normalized_phone:
            # Check if phone is missing or different
            cursor.execute('SELECT primary_phone_e164 FROM parents WHERE parent_id = ?', (parent_id,))
            current_phone = cursor.fetchone()[0]
            if not current_phone or current_phone.strip() == '':
                updates.append('primary_phone_e164 = ?')
                values.append(normalized_phone)
                print(f"  → Will update phone: {normalized_phone}")
    
    if updates:
        values.append(parent_id)
        query = f"UPDATE parents SET {', '.join(updates)}, updated_at = datetime('now') WHERE parent_id = ?"
        cursor.execute(query, values)
        conn.commit()
        return True
    
    return False


def update_from_notion():
    """Main function to update parents from Notion CSV"""
    print("=" * 60)
    print("Updating parents from Notion_clients.csv")
    print("=" * 60)
    
    # Read CSV
    notion_clients = read_notion_csv()
    if not notion_clients:
        print("No data to process")
        return
    
    # Show column names
    if notion_clients:
        print(f"\nCSV columns: {', '.join(notion_clients[0].keys())}")
    
    # Get database connection
    conn = get_connection()
    
    updated_count = 0
    not_found_count = 0
    skipped_count = 0
    
    for i, row in enumerate(notion_clients, 1):
        # Try to extract name and contact info - adjust column names as needed
        # Handle BOM in column names
        name = ''
        first_name = ''
        last_name = ''
        email = ''
        phone = ''
        
        # Try with BOM and without
        for key in row.keys():
            key_clean = key.strip('\ufeff')
            if key_clean.lower() in ['name']:
                name = row[key] or ''
            if key_clean.lower() in ['email', 'e-mail']:
                email = row[key] or ''
            if key_clean.lower() in ['phone', 'phone number']:
                phone = row[key] or ''
        
        # Extract name
        name = name or row.get('Name', '') or row.get('name', '')
        first_name = row.get('First Name', '') or row.get('first_name', '')
        last_name = row.get('Last Name', '') or row.get('last_name', '')
        email = email or row.get('Email', '') or row.get('email', '') or row.get('E-mail', '')
        phone = phone or row.get('Phone', '') or row.get('phone', '') or row.get('Phone Number', '')
        
        # Parse name if first/last not separate
        if name and not first_name:
            name_parts = name.strip().split(' ', 1)
            first_name = name_parts[0]
            last_name = name_parts[1] if len(name_parts) > 1 else ''
        
        if not first_name:
            print(f"Row {i}: Skipping - no name found")
            skipped_count += 1
            continue
        
        print(f"\nRow {i}: {first_name} {last_name}")
        
        # Find parent
        parent = find_parent_by_name(first_name, last_name, conn)
        if not parent:
            print(f"  ✗ Not found in database")
            not_found_count += 1
            continue
        
        print(f"  ✓ Found: {parent['first_name']} {parent['last_name']}")
        
        # Update if needed
        if update_parent_contact(parent['parent_id'], email, phone, conn):
            updated_count += 1
        else:
            print(f"  - No updates needed (both email and phone already present or invalid)")
            skipped_count += 1
    
    conn.close()
    
    print("\n" + "=" * 60)
    print("Summary:")
    print(f"  Updated: {updated_count} parents")
    print(f"  Not found: {not_found_count} parents")
    print(f"  Skipped: {skipped_count} rows")
    print("=" * 60)


if __name__ == '__main__':
    update_from_notion()

