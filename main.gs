/**
 * Main processing function for RawIntake data
 */

/**
 * Find existing subscription by source_intake_id and student_id
 * @param {Sheet} subscriptionsSheet - Subscriptions sheet
 * @param {string} sourceIntakeId - Source intake ID
 * @param {string} studentId - Student ID
 * @return {Object|null} Subscription object with row index or null
 */
function findExistingSubscription(subscriptionsSheet, sourceIntakeId, studentId) {
  const headers = getHeaders(subscriptionsSheet);
  const rows = readDataRows(subscriptionsSheet);
  
  const sourceIntakeIdColIdx = headers.indexOf('source_intake_id');
  const studentIdColIdx = headers.indexOf('student_id');
  
  if (sourceIntakeIdColIdx === -1 || studentIdColIdx === -1) {
    return null;
  }
  
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    const rowSourceIntakeId = row[sourceIntakeIdColIdx] ? row[sourceIntakeIdColIdx].toString() : '';
    const rowStudentId = row[studentIdColIdx] ? row[studentIdColIdx].toString() : '';
    
    if (rowSourceIntakeId === sourceIntakeId && rowStudentId === studentId) {
      return {
        rowIndex: i,
        data: rowToObject(row, headers)
      };
    }
  }
  
  return null;
}

/**
 * Create or update subscription
 * @param {Sheet} subscriptionsSheet - Subscriptions sheet
 * @param {Object} subscriptionData - Subscription data
 * @return {string} subscription_id
 */
function upsertSubscription(subscriptionsSheet, subscriptionData) {
  const existing = findExistingSubscription(
    subscriptionsSheet,
    subscriptionData.sourceIntakeId,
    subscriptionData.studentId
  );
  
  const headers = getHeaders(subscriptionsSheet);
  const now = getCurrentTimestamp();
  
  if (existing) {
    // Update existing subscription (idempotent - don't change if already exists)
    return existing.data[headers.indexOf('subscription_id')].toString();
  } else {
    // Create new subscription
    const subscriptionId = generateUUID();
    const newRow = [];
    
    for (const header of headers) {
      switch (header) {
        case 'subscription_id':
          newRow.push(subscriptionId);
          break;
        case 'student_id':
          newRow.push(subscriptionData.studentId || '');
          break;
        case 'type':
          newRow.push(subscriptionData.type || 'lead_form');
          break;
        case 'status':
          newRow.push(subscriptionData.status || 'lead');
          break;
        case 'instrument_or_program':
          newRow.push(subscriptionData.instrumentOrProgram || '');
          break;
        case 'source_form_name':
          newRow.push(subscriptionData.sourceFormName || '');
          break;
        case 'source_submission_date':
          newRow.push(subscriptionData.sourceSubmissionDate || '');
          break;
        case 'source_intake_id':
          newRow.push(subscriptionData.sourceIntakeId || '');
          break;
        case 'notes':
          newRow.push(subscriptionData.notes || '');
          break;
        case 'created_at':
          newRow.push(now);
          break;
        case 'updated_at':
          newRow.push(now);
          break;
        default:
          newRow.push('');
          break;
      }
    }
    
    appendRows(subscriptionsSheet, [newRow]);
    return subscriptionId;
  }
}

/**
 * Determine subscription type from form name
 * @param {string} formName - Form name
 * @return {string} 'trial' or 'lead_form'
 */
function determineSubscriptionType(formName) {
  if (!formName) return 'lead_form';
  
  const formNameLower = formName.toString().toLowerCase();
  if (formNameLower.includes('trial')) {
    return 'trial';
  }
  return 'lead_form';
}

/**
 * Determine subscription status from type
 * @param {string} type - Subscription type
 * @return {string} 'trial_booked' or 'lead'
 */
function determineSubscriptionStatus(type) {
  if (type === 'trial') {
    return 'trial_booked';
  }
  return 'lead';
}

/**
 * Process a single raw intake row
 * @param {Spreadsheet} spreadsheet - The spreadsheet
 * @param {Object} rawRow - Raw intake row object
 * @param {number} rowIndex - Row index in RawIntake (0-based, excluding header)
 * @return {Object} Result object with success status and any error
 */
function processRawIntakeRow(spreadsheet, rawRow, rowIndex) {
  try {
    // Get sheets
    const rawIntakeSheet = spreadsheet.getSheetByName('RawIntake');
    const parentsSheet = spreadsheet.getSheetByName('Parents');
    const studentsSheet = spreadsheet.getSheetByName('Students');
    const subscriptionsSheet = spreadsheet.getSheetByName('Subscriptions');
    
    if (!rawIntakeSheet || !parentsSheet || !studentsSheet || !subscriptionsSheet) {
      return {
        success: false,
        error: 'Required sheets not found'
      };
    }
    
    const rawIntakeHeaders = getHeaders(rawIntakeSheet);
    
    // Generate intake_id if missing
    let intakeId = rawRow['intake_id'];
    if (!intakeId || intakeId.toString().trim() === '') {
      intakeId = generateUUID();
      const intakeIdColIdx = rawIntakeHeaders.indexOf('intake_id');
      if (intakeIdColIdx !== -1) {
        const actualRow = rowIndex + 2; // +1 for header, +1 for 0-based index
        rawIntakeSheet.getRange(actualRow, intakeIdColIdx + 1).setValue(intakeId);
        rawRow['intake_id'] = intakeId;
      }
    } else {
      intakeId = intakeId.toString();
    }
    
    // Upsert parent
    const parentId = upsertParent(parentsSheet, {
      phone: rawRow['Number'] || '',
      email: rawRow['Email'] || '',
      firstName: rawRow['First Name'] || '',
      lastName: rawRow['Last Name'] || '',
      preferredChannel: rawRow['Preferred'] || '',
      language: rawRow['Language'] || '',
      postalCode: rawRow['Postal Code'] || ''
    });
    
    // Parse and upsert students
    const studentDataArray = parseStudentsFromRawRow(rawRow);
    const studentIds = [];
    
    for (const studentData of studentDataArray) {
      const studentId = upsertStudent(studentsSheet, {
        parentId: parentId,
        firstName: studentData.firstName,
        lastName: studentData.lastName,
        ageText: studentData.ageText,
        ageYears: studentData.ageYears,
        programInterest: studentData.programInterest
      });
      studentIds.push(studentId);
    }
    
    // Create subscriptions for each student
    const formName = rawRow['Form Name'] || '';
    const submissionDate = rawRow['Submission Date'] || '';
    const program = rawRow['Program'] || '';
    const notes = rawRow['Notes'] || '';
    
    const subscriptionType = determineSubscriptionType(formName);
    const subscriptionStatus = determineSubscriptionStatus(subscriptionType);
    
    for (const studentId of studentIds) {
      upsertSubscription(subscriptionsSheet, {
        studentId: studentId,
        type: subscriptionType,
        status: subscriptionStatus,
        instrumentOrProgram: program,
        sourceFormName: formName,
        sourceSubmissionDate: submissionDate,
        sourceIntakeId: intakeId,
        notes: notes
      });
    }
    
    // Mark row as processed
    const processingStatusColIdx = rawIntakeHeaders.indexOf('processing_status');
    const processedAtColIdx = rawIntakeHeaders.indexOf('processed_at');
    const processingErrorColIdx = rawIntakeHeaders.indexOf('processing_error');
    const actualRow = rowIndex + 2; // +1 for header, +1 for 0-based index
    
    if (processingStatusColIdx !== -1) {
      rawIntakeSheet.getRange(actualRow, processingStatusColIdx + 1).setValue('processed');
    }
    if (processedAtColIdx !== -1) {
      rawIntakeSheet.getRange(actualRow, processedAtColIdx + 1).setValue(getCurrentTimestamp());
    }
    if (processingErrorColIdx !== -1) {
      rawIntakeSheet.getRange(actualRow, processingErrorColIdx + 1).setValue('');
    }
    
    return {
      success: true,
      error: null
    };
    
  } catch (error) {
    return {
      success: false,
      error: error.toString()
    };
  }
}

/**
 * Main processing function - processes all new RawIntake rows
 * This function is idempotent and safe to re-run
 */
function processNewRawIntake() {
  const spreadsheet = SpreadsheetApp.getActiveSpreadsheet();
  
  // Initialize schemas
  initializeSchemas(spreadsheet);
  
  // Get RawIntake sheet
  const rawIntakeSheet = spreadsheet.getSheetByName('RawIntake');
  if (!rawIntakeSheet) {
    Logger.log('RawIntake sheet not found');
    return;
  }
  
  // Read all rows
  const headers = getHeaders(rawIntakeSheet);
  const rows = readDataRows(rawIntakeSheet);
  
  if (rows.length === 0) {
    Logger.log('No rows to process');
    return;
  }
  
  // Find column indices
  const processingStatusColIdx = headers.indexOf('processing_status');
  const processingErrorColIdx = headers.indexOf('processing_error');
  
  if (processingStatusColIdx === -1) {
    Logger.log('processing_status column not found');
    return;
  }
  
  // Process each row
  let processedCount = 0;
  let errorCount = 0;
  
  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    const rowObj = rowToObject(row, headers);
    
    // Check if already processed
    const processingStatus = row[processingStatusColIdx];
    if (processingStatus && processingStatus.toString().trim().toLowerCase() === 'processed') {
      continue; // Skip already processed rows
    }
    
    // Process the row
    const result = processRawIntakeRow(spreadsheet, rowObj, i);
    
    if (result.success) {
      processedCount++;
    } else {
      errorCount++;
      // Record error
      if (processingErrorColIdx !== -1) {
        const actualRow = i + 2; // +1 for header, +1 for 0-based index
        rawIntakeSheet.getRange(actualRow, processingErrorColIdx + 1).setValue(result.error || 'Unknown error');
        // Also set processing_status to 'error'
        if (processingStatusColIdx !== -1) {
          rawIntakeSheet.getRange(actualRow, processingStatusColIdx + 1).setValue('error');
        }
      }
      Logger.log(`Error processing row ${i + 2}: ${result.error}`);
    }
  }
  
  Logger.log(`Processing complete: ${processedCount} processed, ${errorCount} errors`);
}

