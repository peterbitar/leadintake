/**
 * Parent deduplication and upsert logic
 */

/**
 * Find existing parent by phone or email
 * @param {Sheet} parentsSheet - Parents sheet
 * @param {string} phoneE164 - Normalized phone in E.164 format
 * @param {string} email - Normalized email
 * @return {Object|null} Parent object with row index or null if not found
 */
function findExistingParent(parentsSheet, phoneE164, email) {
  const headers = getHeaders(parentsSheet);
  const rows = readDataRows(parentsSheet);
  
  const phoneColIdx = headers.indexOf('primary_phone_e164');
  const emailColIdx = headers.indexOf('primary_email');
  
  if (phoneColIdx === -1 || emailColIdx === -1) {
    return null;
  }
  
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    const rowPhone = row[phoneColIdx] ? normalizePhoneE164(row[phoneColIdx].toString()) : null;
    const rowEmail = row[emailColIdx] ? normalizeEmail(row[emailColIdx].toString()) : null;
    
    // Match by phone (E.164)
    if (phoneE164 && rowPhone && phoneE164 === rowPhone) {
      return {
        rowIndex: i,
        data: rowToObject(row, headers)
      };
    }
    
    // Match by email
    if (email && rowEmail && email === rowEmail) {
      return {
        rowIndex: i,
        data: rowToObject(row, headers)
      };
    }
  }
  
  return null;
}

/**
 * Upsert a parent record
 * @param {Sheet} parentsSheet - Parents sheet
 * @param {Object} parentData - Parent data object
 * @return {string} parent_id
 */
function upsertParent(parentsSheet, parentData) {
  const phoneE164 = normalizePhoneE164(parentData.phone || '');
  const email = normalizeEmail(parentData.email || '');
  
  // Find existing parent
  const existing = findExistingParent(parentsSheet, phoneE164, email);
  
  const headers = getHeaders(parentsSheet);
  const now = getCurrentTimestamp();
  
  if (existing) {
    // Update existing parent
    const row = existing.data;
    const rowIndex = existing.rowIndex;
    
    // Update fields (preserve existing values if new ones are empty)
    const updatedRow = [];
    for (let i = 0; i < headers.length; i++) {
      const header = headers[i];
      let value = row[i] || '';
      
      switch (header) {
        case 'primary_phone_e164':
          value = phoneE164 || value || '';
          break;
        case 'primary_email':
          value = email || value || '';
          break;
        case 'first_name':
          value = parentData.firstName || value || '';
          break;
        case 'last_name':
          value = parentData.lastName || value || '';
          break;
        case 'preferred_channel':
          value = parentData.preferredChannel || value || '';
          break;
        case 'language':
          value = parentData.language || value || '';
          break;
        case 'postal_code':
          value = parentData.postalCode || value || '';
          break;
        case 'status':
          value = row[headers.indexOf('status')] || 'new';
          break;
        case 'updated_at':
          value = now;
          break;
        case 'parent_id':
          // Keep existing
          break;
        case 'created_at':
          // Keep existing
          break;
        case 'error':
          // Clear error on update
          value = '';
          break;
        default:
          // Keep existing value
          break;
      }
      
      updatedRow.push(value);
    }
    
    updateRow(parentsSheet, rowIndex, updatedRow);
    return row[headers.indexOf('parent_id')].toString();
  } else {
    // Create new parent
    const parentId = generateUUID();
    const newRow = [];
    
    for (const header of headers) {
      switch (header) {
        case 'parent_id':
          newRow.push(parentId);
          break;
        case 'primary_phone_e164':
          newRow.push(phoneE164 || '');
          break;
        case 'primary_email':
          newRow.push(email || '');
          break;
        case 'first_name':
          newRow.push(parentData.firstName || '');
          break;
        case 'last_name':
          newRow.push(parentData.lastName || '');
          break;
        case 'preferred_channel':
          newRow.push(parentData.preferredChannel || '');
          break;
        case 'language':
          newRow.push(parentData.language || '');
          break;
        case 'postal_code':
          newRow.push(parentData.postalCode || '');
          break;
        case 'status':
          newRow.push('new');
          break;
        case 'created_at':
          newRow.push(now);
          break;
        case 'updated_at':
          newRow.push(now);
          break;
        case 'error':
          newRow.push('');
          break;
        default:
          newRow.push('');
          break;
      }
    }
    
    appendRows(parentsSheet, [newRow]);
    return parentId;
  }
}

/**
 * Get parent by ID
 * @param {Sheet} parentsSheet - Parents sheet
 * @param {string} parentId - Parent ID
 * @return {Object|null} Parent object or null
 */
function getParentById(parentsSheet, parentId) {
  const headers = getHeaders(parentsSheet);
  const rows = readDataRows(parentsSheet);
  
  const parentIdColIdx = headers.indexOf('parent_id');
  if (parentIdColIdx === -1) return null;
  
  for (const row of rows) {
    if (row[parentIdColIdx] && row[parentIdColIdx].toString() === parentId) {
      return rowToObject(row, headers);
    }
  }
  
  return null;
}

