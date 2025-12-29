/**
 * Sheet management and schema operations
 */

/**
 * Get or create a sheet by name
 * @param {Spreadsheet} spreadsheet - The spreadsheet object
 * @param {string} sheetName - Name of the sheet
 * @return {Sheet} The sheet object
 */
function getOrCreateSheet(spreadsheet, sheetName) {
  let sheet = spreadsheet.getSheetByName(sheetName);
  if (!sheet) {
    sheet = spreadsheet.insertSheet(sheetName);
  }
  return sheet;
}

/**
 * Ensure RawIntake sheet has required columns
 * @param {Sheet} sheet - RawIntake sheet
 */
function ensureRawIntakeSchema(sheet) {
  const requiredColumns = [
    'Form Name',
    'Submission Date',
    'First Name',
    'Last Name',
    'Email',
    'Number',
    'Student',
    'Age',
    'Program',
    'Language',
    'Postal Code',
    'Lead',
    'Notes',
    'Preferred',
    'intake_id',
    'processing_status',
    'processed_at',
    'processing_error'
  ];
  
  const headerRow = 1;
  const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
  
  // Check if headers exist, if not create them
  if (headers.length === 0 || headers[0] === '') {
    sheet.getRange(1, 1, 1, requiredColumns.length).setValues([requiredColumns]);
    return;
  }
  
  // Find missing columns and add them
  const missingColumns = [];
  const existingHeaders = headers.map(h => h.toString().trim());
  
  for (const col of requiredColumns) {
    if (!existingHeaders.includes(col)) {
      missingColumns.push(col);
    }
  }
  
  if (missingColumns.length > 0) {
    const lastCol = sheet.getLastColumn();
    const startCol = lastCol + 1;
    sheet.getRange(1, startCol, 1, missingColumns.length).setValues([missingColumns]);
  }
}

/**
 * Ensure Parents sheet has required schema
 * @param {Sheet} sheet - Parents sheet
 */
function ensureParentsSchema(sheet) {
  const requiredColumns = [
    'parent_id',
    'primary_phone_e164',
    'primary_email',
    'first_name',
    'last_name',
    'preferred_channel',
    'language',
    'postal_code',
    'status',
    'created_at',
    'updated_at',
    'error'
  ];
  
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, requiredColumns.length).setValues([requiredColumns]);
  } else {
    const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
    const existingHeaders = headers.map(h => h.toString().trim());
    
    if (existingHeaders.length === 0 || existingHeaders[0] === '') {
      sheet.getRange(1, 1, 1, requiredColumns.length).setValues([requiredColumns]);
    }
  }
}

/**
 * Ensure Students sheet has required schema
 * @param {Sheet} sheet - Students sheet
 */
function ensureStudentsSchema(sheet) {
  const requiredColumns = [
    'student_id',
    'parent_id',
    'first_name',
    'last_name',
    'age_text',
    'age_years',
    'program_interest',
    'created_at',
    'updated_at'
  ];
  
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, requiredColumns.length).setValues([requiredColumns]);
  } else {
    const headers = sheet.getRange(1, 1, sheet.getLastColumn()).getValues()[0];
    const existingHeaders = headers.map(h => h.toString().trim());
    
    if (existingHeaders.length === 0 || existingHeaders[0] === '') {
      sheet.getRange(1, 1, 1, requiredColumns.length).setValues([requiredColumns]);
    }
  }
}

/**
 * Ensure Subscriptions sheet has required schema
 * @param {Sheet} sheet - Subscriptions sheet
 */
function ensureSubscriptionsSchema(sheet) {
  const requiredColumns = [
    'subscription_id',
    'student_id',
    'type',
    'status',
    'instrument_or_program',
    'source_form_name',
    'source_submission_date',
    'source_intake_id',
    'notes',
    'created_at',
    'updated_at'
  ];
  
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, requiredColumns.length).setValues([requiredColumns]);
  } else {
    const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
    const existingHeaders = headers.map(h => h.toString().trim());
    
    if (existingHeaders.length === 0 || existingHeaders[0] === '') {
      sheet.getRange(1, 1, 1, requiredColumns.length).setValues([requiredColumns]);
    }
  }
}

/**
 * Initialize all sheet schemas
 * @param {Spreadsheet} spreadsheet - The spreadsheet
 */
function initializeSchemas(spreadsheet) {
  const rawIntakeSheet = getOrCreateSheet(spreadsheet, 'RawIntake');
  ensureRawIntakeSchema(rawIntakeSheet);
  
  const parentsSheet = getOrCreateSheet(spreadsheet, 'Parents');
  ensureParentsSchema(parentsSheet);
  
  const studentsSheet = getOrCreateSheet(spreadsheet, 'Students');
  ensureStudentsSchema(studentsSheet);
  
  const subscriptionsSheet = getOrCreateSheet(spreadsheet, 'Subscriptions');
  ensureSubscriptionsSchema(subscriptionsSheet);
}

/**
 * Get column index by name from header row
 * @param {Sheet} sheet - The sheet
 * @param {string} columnName - Name of the column
 * @return {number} Column index (1-based) or -1 if not found
 */
function getColumnIndex(sheet, columnName) {
  const headerRow = 1;
  const numCols = sheet.getLastColumn();
  if (numCols === 0) return -1;
  
  const headers = sheet.getRange(headerRow, 1, 1, numCols).getValues()[0];
  for (let i = 0; i < headers.length; i++) {
    if (headers[i].toString().trim() === columnName) {
      return i + 1; // 1-based index
    }
  }
  return -1;
}

/**
 * Read all data rows from a sheet (excluding header)
 * @param {Sheet} sheet - The sheet
 * @return {Array<Array>} Array of row arrays
 */
function readDataRows(sheet) {
  const lastRow = sheet.getLastRow();
  if (lastRow <= 1) return [];
  
  const numCols = sheet.getLastColumn();
  if (numCols === 0) return [];
  
  return sheet.getRange(2, 1, lastRow - 1, numCols).getValues();
}

/**
 * Get header row as array
 * @param {Sheet} sheet - The sheet
 * @return {Array<string>} Array of header names
 */
function getHeaders(sheet) {
  const numCols = sheet.getLastColumn();
  if (numCols === 0) return [];
  
  return sheet.getRange(1, 1, 1, numCols).getValues()[0].map(h => h.toString().trim());
}

/**
 * Convert row array to object using headers
 * @param {Array} row - Row data array
 * @param {Array<string>} headers - Header names
 * @return {Object} Row as object with header keys
 */
function rowToObject(row, headers) {
  const obj = {};
  for (let i = 0; i < headers.length && i < row.length; i++) {
    obj[headers[i]] = row[i];
  }
  return obj;
}

/**
 * Append rows to sheet in batch
 * @param {Sheet} sheet - The sheet
 * @param {Array<Array>} rows - Array of row arrays to append
 */
function appendRows(sheet, rows) {
  if (rows.length === 0) return;
  
  const lastRow = sheet.getLastRow();
  const numCols = rows[0].length;
  const startRow = lastRow + 1;
  
  sheet.getRange(startRow, 1, rows.length, numCols).setValues(rows);
}

/**
 * Update a specific row by row number (1-based, excluding header)
 * @param {Sheet} sheet - The sheet
 * @param {number} rowNum - Row number (1-based, excluding header, so 1 = first data row)
 * @param {Array} values - Array of values to set
 */
function updateRow(sheet, rowNum, values) {
  const actualRow = rowNum + 1; // +1 for header row
  const numCols = values.length;
  sheet.getRange(actualRow, 1, 1, numCols).setValues([values]);
}

