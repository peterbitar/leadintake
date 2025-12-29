"""
Merge duplicate clients (parents) in the database
Merges by phone or email, keeping the oldest record and moving all students/subscriptions
"""

from database import get_connection
from util import normalize_phone_e164, normalize_email
import sqlite3


def find_duplicates_by_phone():
    """Find duplicate parents by phone number"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT primary_phone_e164, COUNT(*) as cnt
        FROM parents
        WHERE primary_phone_e164 IS NOT NULL AND primary_phone_e164 != ''
        GROUP BY primary_phone_e164
        HAVING cnt > 1
        ORDER BY cnt DESC
    ''')
    
    duplicates = []
    for row in cursor.fetchall():
        phone = row[0]
        cursor.execute('''
            SELECT parent_id, first_name, last_name, primary_email, created_at
            FROM parents
            WHERE primary_phone_e164 = ?
            ORDER BY created_at ASC
        ''', (phone,))
        parents = [dict(p) for p in cursor.fetchall()]
        duplicates.append({
            'type': 'phone',
            'key': phone,
            'parents': parents
        })
    
    conn.close()
    return duplicates


def find_duplicates_by_email():
    """Find duplicate parents by email"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT primary_email, COUNT(*) as cnt
        FROM parents
        WHERE primary_email IS NOT NULL AND primary_email != ''
        GROUP BY primary_email
        HAVING cnt > 1
        ORDER BY cnt DESC
    ''')
    
    duplicates = []
    for row in cursor.fetchall():
        email = row[0]
        cursor.execute('''
            SELECT parent_id, first_name, last_name, primary_phone_e164, created_at
            FROM parents
            WHERE primary_email = ?
            ORDER BY created_at ASC
        ''', (email,))
        parents = [dict(p) for p in cursor.fetchall()]
        duplicates.append({
            'type': 'email',
            'key': email,
            'parents': parents
        })
    
    conn.close()
    return duplicates


def find_duplicates_by_name():
    """Find duplicate parents by name (first + last)"""
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT LOWER(TRIM(first_name)), LOWER(TRIM(last_name)), COUNT(*) as cnt
        FROM parents
        WHERE (first_name IS NOT NULL AND first_name != '')
        AND (last_name IS NOT NULL AND last_name != '')
        GROUP BY LOWER(TRIM(first_name)), LOWER(TRIM(last_name))
        HAVING cnt > 1
        ORDER BY cnt DESC
    ''')
    
    duplicates = []
    for row in cursor.fetchall():
        first_name = row[0]
        last_name = row[1]
        cursor.execute('''
            SELECT parent_id, first_name, last_name, primary_email, primary_phone_e164, created_at
            FROM parents
            WHERE LOWER(TRIM(first_name)) = LOWER(?)
            AND LOWER(TRIM(last_name)) = LOWER(?)
            ORDER BY created_at ASC
        ''', (first_name, last_name))
        parents = [dict(p) for p in cursor.fetchall()]
        duplicates.append({
            'type': 'name',
            'key': f"{first_name} {last_name}",
            'parents': parents
        })
    
    conn.close()
    return duplicates


def merge_parents(keep_parent_id, merge_parent_ids, conn):
    """Merge duplicate parents by moving students/subscriptions to the kept parent"""
    cursor = conn.cursor()
    merged_count = 0
    
    for merge_parent_id in merge_parent_ids:
        # Move students
        cursor.execute('''
            UPDATE students
            SET parent_id = ?, updated_at = datetime('now')
            WHERE parent_id = ?
        ''', (keep_parent_id, merge_parent_id))
        students_moved = cursor.rowcount
        
        # Update parent status if the merged parent has a better status
        cursor.execute('SELECT status FROM parents WHERE parent_id = ?', (merge_parent_id,))
        merge_status = cursor.fetchone()
        if merge_status:
            merge_status = merge_status[0]
            cursor.execute('SELECT status FROM parents WHERE parent_id = ?', (keep_parent_id,))
            keep_status = cursor.fetchone()
            if keep_status:
                keep_status = keep_status[0]
                # Status priority: active > trial_scheduled > new > stopped > lost > post_trial
                status_priority = {
                    'active': 5,
                    'trial_scheduled': 4,
                    'new': 3,
                    'stopped': 2,
                    'lost': 1,
                    'post_trial': 0
                }
                if status_priority.get(merge_status, 0) > status_priority.get(keep_status, 0):
                    cursor.execute('''
                        UPDATE parents
                        SET status = ?, updated_at = datetime('now')
                        WHERE parent_id = ?
                    ''', (merge_status, keep_parent_id))
        
        # Merge contact info if missing in kept parent
        cursor.execute('''
            SELECT primary_email, primary_phone_e164
            FROM parents
            WHERE parent_id = ?
        ''', (merge_parent_id,))
        merge_info = cursor.fetchone()
        if merge_info:
            updates = []
            values = []
            if merge_info[0] and merge_info[0].strip():
                cursor.execute('SELECT primary_email FROM parents WHERE parent_id = ?', (keep_parent_id,))
                keep_email = cursor.fetchone()[0]
                if not keep_email or not keep_email.strip():
                    updates.append('primary_email = ?')
                    values.append(merge_info[0])
            
            if merge_info[1] and merge_info[1].strip():
                cursor.execute('SELECT primary_phone_e164 FROM parents WHERE parent_id = ?', (keep_parent_id,))
                keep_phone = cursor.fetchone()[0]
                if not keep_phone or not keep_phone.strip():
                    updates.append('primary_phone_e164 = ?')
                    values.append(merge_info[1])
            
            if updates:
                values.append(keep_parent_id)
                cursor.execute(f'''
                    UPDATE parents
                    SET {', '.join(updates)}, updated_at = datetime('now')
                    WHERE parent_id = ?
                ''', values)
        
        # Delete the duplicate parent
        cursor.execute('DELETE FROM parents WHERE parent_id = ?', (merge_parent_id,))
        deleted = cursor.rowcount
        
        merged_count += 1
        print(f"  ✓ Merged {merge_parent_id[:8]}... into {keep_parent_id[:8]}... ({students_moved} students moved)")
    
    conn.commit()
    return merged_count


def merge_duplicates():
    """Main function to merge all duplicates"""
    print("=" * 60)
    print("Merging duplicate clients")
    print("=" * 60)
    
    # Find duplicates
    phone_dups = find_duplicates_by_phone()
    email_dups = find_duplicates_by_email()
    name_dups = find_duplicates_by_name()
    
    print(f"\nFound {len(phone_dups)} sets of duplicates by phone")
    print(f"Found {len(email_dups)} sets of duplicates by email")
    print(f"Found {len(name_dups)} sets of duplicates by name")
    
    # Track which parents we've already merged (to avoid double-processing)
    merged_parent_ids = set()
    total_merged = 0
    
    conn = get_connection()
    
    # Process phone duplicates
    for dup_set in phone_dups:
        parents = dup_set['parents']
        # Filter out already merged parents
        parents = [p for p in parents if p['parent_id'] not in merged_parent_ids]
        if len(parents) <= 1:
            continue
        
        # Keep the oldest (first) parent, merge the rest
        keep_parent = parents[0]
        merge_parents_list = [p['parent_id'] for p in parents[1:]]
        
        print(f"\nMerging {len(parents)} parents with phone {dup_set['key']}:")
        print(f"  Keeping: {keep_parent['first_name']} {keep_parent['last_name']} ({keep_parent['parent_id'][:8]}...)")
        
        merged = merge_parents(keep_parent['parent_id'], merge_parents_list, conn)
        total_merged += merged
        
        # Mark all as processed
        merged_parent_ids.add(keep_parent['parent_id'])
        merged_parent_ids.update(merge_parents_list)
    
    # Process email duplicates (only if not already merged)
    for dup_set in email_dups:
        parents = dup_set['parents']
        # Filter out already merged parents
        parents = [p for p in parents if p['parent_id'] not in merged_parent_ids]
        if len(parents) <= 1:
            continue
        
        # Keep the oldest (first) parent, merge the rest
        keep_parent = parents[0]
        merge_parents_list = [p['parent_id'] for p in parents[1:]]
        
        print(f"\nMerging {len(parents)} parents with email {dup_set['key']}:")
        print(f"  Keeping: {keep_parent['first_name']} {keep_parent['last_name']} ({keep_parent['parent_id'][:8]}...)")
        
        merged = merge_parents(keep_parent['parent_id'], merge_parents_list, conn)
        total_merged += merged
        
        # Mark all as processed
        merged_parent_ids.add(keep_parent['parent_id'])
        merged_parent_ids.update(merge_parents_list)
    
    # Process name duplicates (only if not already merged)
    for dup_set in name_dups:
        parents = dup_set['parents']
        # Filter out already merged parents
        parents = [p for p in parents if p['parent_id'] not in merged_parent_ids]
        if len(parents) <= 1:
            continue
        
        # Keep the oldest (first) parent, merge the rest
        keep_parent = parents[0]
        merge_parents_list = [p['parent_id'] for p in parents[1:]]
        
        print(f"\nMerging {len(parents)} parents with name {dup_set['key']}:")
        print(f"  Keeping: {keep_parent['first_name']} {keep_parent['last_name']} ({keep_parent['parent_id'][:8]}...)")
        
        merged = merge_parents(keep_parent['parent_id'], merge_parents_list, conn)
        total_merged += merged
        
        # Mark all as processed
        merged_parent_ids.add(keep_parent['parent_id'])
        merged_parent_ids.update(merge_parents_list)
    
    conn.close()
    
    print("\n" + "=" * 60)
    print(f"Summary: Merged {total_merged} duplicate parent records")
    print("=" * 60)
    
    # Verify no duplicates remain
    conn = get_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT COUNT(*) FROM (
            SELECT primary_phone_e164
            FROM parents
            WHERE primary_phone_e164 IS NOT NULL AND primary_phone_e164 != ''
            GROUP BY primary_phone_e164
            HAVING COUNT(*) > 1
        )
    ''')
    remaining_phone_dups = cursor.fetchone()[0]
    
    cursor.execute('''
        SELECT COUNT(*) FROM (
            SELECT primary_email
            FROM parents
            WHERE primary_email IS NOT NULL AND primary_email != ''
            GROUP BY primary_email
            HAVING COUNT(*) > 1
        )
    ''')
    remaining_email_dups = cursor.fetchone()[0]
    
    cursor.execute('''
        SELECT COUNT(*) FROM (
            SELECT LOWER(TRIM(first_name)), LOWER(TRIM(last_name))
            FROM parents
            WHERE (first_name IS NOT NULL AND first_name != '')
            AND (last_name IS NOT NULL AND last_name != '')
            GROUP BY LOWER(TRIM(first_name)), LOWER(TRIM(last_name))
            HAVING COUNT(*) > 1
        )
    ''')
    remaining_name_dups = cursor.fetchone()[0]
    
    print(f"\nRemaining duplicates:")
    print(f"  By phone: {remaining_phone_dups}")
    print(f"  By email: {remaining_email_dups}")
    print(f"  By name: {remaining_name_dups}")
    
    cursor.execute('SELECT COUNT(*) FROM parents')
    total = cursor.fetchone()[0]
    print(f"\nTotal parents after merge: {total}")
    
    conn.close()


if __name__ == '__main__':
    merge_duplicates()

